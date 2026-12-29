"""Home Spotify gestures and media client startup. Fictional players and empty files only."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run, virtual_pointer


PLAYERS = """
    component Fictional: QtObject {
        required property string dbusName
        readonly property string trackTitle: "Static fixture"
        readonly property string trackArtist: "Constant"
        property bool canTogglePlaying: true
        property bool isPlaying: true
        readonly property bool canGoPrevious: false
        readonly property bool canGoNext: false
        readonly property bool lengthSupported: false
        readonly property int playbackState: 1
        signal trackChanged()
        signal positionChanged()
    }
    Fictional { id: first; dbusName: "org.mpris.MediaPlayer2.chromium.instance111" }
    Fictional { id: other; dbusName: "org.mpris.MediaPlayer2.chromium.instance222" }
    Fictional { id: replacement; dbusName: first.dbusName }
    property var fixtures: [first, other]

    // Observe the actual grab, not just the requested player state. Changing
    // the Now Playing action list can destroy and rebuild its delegates.
    property var oldArea: null
    property var oldDelegate: null
    function inspectPress(start) {
        let area = null
        function visit(item) {
            if (!item.visible) return
            if (item instanceof MouseArea && item.pressed) area = item
            for (const child of item.children) visit(child)
        }
        visit(content)
        if (start) {
            oldArea = area
            oldDelegate = area?.parent ?? null
        }
        let glyph = ""
        if (area) for (const node of area.parent.children)
            if (node.name === "play" || node.name === "pause") glyph = node.name
        console.log("TOGGLE_OBS", JSON.stringify({
            glyph, held: !!area && area === oldArea && area.parent === oldDelegate,
            alive: !!oldDelegate, pid: spotifyPid, original: music === first,
            absent: music === null, openPressed: area?.parent.index === 0,
            focused: content.activeFocus, capable: canToggleMusic, playing: music?.isPlaying,
            detail: nowPlaying, pending: !!pendingMedia
        }))
    }
"""
EVENT = """
        if (e.event === "fixture") {
            if (e.present !== undefined) fixtures = e.present ? [first, other] : []
            if (e.playing !== undefined) first.isPlaying = e.playing
            if (e.capable !== undefined) first.canTogglePlaying = e.capable
            if (e.replace !== undefined) fixtures = [e.replace ? replacement : first, other]
            if (e.focus !== undefined) {
                if (e.focus) content.forceActiveFocus()
                else spare.forceActiveFocus()
            }
            inspectPress(e.start)
            return
        }
"""


def prepare(root):
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DASHBOARD / name, root / name)
    for name in ("SpotifyWidget.qml", "NowPlaying.qml", "shell.qml"):
        path = root / name
        source = path.read_text().replace("import Quickshell.Services.Mpris", "")
        source = source.replace("MprisPlaybackState.Paused", "2").replace("MprisPlaybackState.Stopped", "0")
        source = source.replace("Mpris.players.values", "fixtures")
        assert "Mpris" not in source
        path.write_text(source)
    shell = root / "shell.qml"
    source = shell.read_text().replace("import Quickshell.Services.Pipewire", "")
    source = source.replace("Pipewire.nodes.values", "[]").replace("Pipewire.defaultAudioSink", "null")
    source = source.replace("Pipewire.preferredDefaultAudioSink = entry.node", 'throw Error("unexpected output")')
    source = source.replace("LC_ALL=C exec wpctl get-volume @DEFAULT_AUDIO_SINK@", "echo unavailable")
    source = source.replace("ShellRoot {", "ShellRoot {" + PLAYERS, 1)
    source = source.replace("function eventReceived(e) {", "function eventReceived(e) {" + EVENT, 1)
    source = source.replace("id: window\n", "id: window\n        Item { id: spare }\n", 1)
    assert "Pipewire" not in source and "wpctl" not in source
    shell.write_text(source)


async def check_open(tv, observe, button):
    """The same tile opens Now Playing or requests the app, never both."""
    def title():
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "1333,193 282x72", "-"], env=tv.env)
        return ppm.split(b"\n", 3)[-1]

    stale = []
    for case in ("loss", "arrival", "loss-back", "arrival-back", "object", "pid", "focus"):
        await tv.event("navigate", page="home")
        present = case not in ("arrival", "arrival-back", "pid")
        await observe(present=present)
        await button(True)
        start = await observe(start=True)
        assert start["openPressed"] and start["held"] and start["pid"] == 111
        assert start["original"] == present and start["absent"] != present
        before = title()
        if case == "object":
            # Same PID and labels, different matching object, then restore.
            changed = await observe(replace=True)
            assert not changed["original"] and not changed["absent"]
            await observe(replace=False)
        elif case == "pid":
            # No matching object on either PID.
            await tv.event("active", spotifyPid=222)
            changed = await observe()
            assert changed["absent"] and changed["pid"] == 222
            await tv.event("active", spotifyPid=111)
        elif case == "focus":
            assert not (await observe(focus=False))["focused"]
            await observe(focus=True)
        else:
            changed = await observe(present=not present)
            assert changed["held"] and changed["absent"] == present and title() != before
            if case.endswith("-back"):
                await observe(present=present)
                assert title() == before
            else:
                present = not present
        end = await observe()
        assert end["pid"] == 111 and end["focused"] and end["held"]
        assert end["original"] == present and end["absent"] != present
        assert not end["detail"] and not tv.calls.read_text()
        await button(False)
        released = await observe()
        if released["detail"] or tv.calls.read_text():
            stale.append((case, released["detail"], tv.calls.read_text().strip()))
            tv.calls.write_text("")
            await tv.event("navigate", page="home")

        await button(True)
        assert (await observe(start=True))["openPressed"]
        assert not tv.calls.read_text()
        await button(False)
        assert (await observe())["detail"] == present
        if not present:
            await tv.expect("app.launch", {"id": "spotify"})
        assert not tv.calls.read_text()

    # The final stable click opened Now Playing. Back retains keyboard focus
    # on Open, including when the metadata source subsequently disappears.
    await tv.keys("Escape", "Return")
    assert (await observe())["detail"] and not tv.calls.read_text()
    await tv.keys("Escape")
    await observe(present=False)
    await tv.keys("Return")
    await tv.expect("app.launch", {"id": "spotify"})
    assert not (await observe())["detail"] and not tv.calls.read_text()
    assert not stale, stale
    print("Home Open: seven interrupted presses, seven fresh clicks and both keyboard routes passed")


async def check(tv, *, opening=False):
    root = tv.calls.parent
    tv.start("wtype", "-s", "95000")
    writer, move, click = await virtual_pointer(root, tv.env)
    stale = []
    samples = 0

    async def observe(**fields):
        nonlocal samples
        await tv.event("fixture", **fields)
        samples += 1
        records = [line.split("TOGGLE_OBS ", 1)[1] for line in (root / "log").read_text(errors="replace").splitlines()
                   if "TOGGLE_OBS " in line]
        assert len(records) == samples
        return json.loads(records[-1])

    async def button(pressed):
        click(states=(int(pressed),))
        await writer.drain()
        await asyncio.sleep(.2 if pressed else .5)

    def pixels(detail):
        region = "931,799 42x42" if detail else "1664,212 34x34"
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", region, "-"], env=tv.env)
        return ppm.split(b"\n", 3)[-1]

    async def command(action):
        await tv.expect("spotify.control", {"pid": 111, "command": action})

    try:
        prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0, textSize=100)
        await tv.event("snapshot", active="", spotifyPid=111, preferences=prefs)
        await tv.event("navigate", page="home")
        if opening:
            move(1300, 245)
            await writer.drain()
            await asyncio.sleep(.35)
            await check_open(tv, observe, button)
            return
        for detail in (False, True):
            label = "Now Playing" if detail else "Home"
            if detail:
                await tv.keys("Up", "Return")
            move(*((981, 843) if detail else (1710, 252)))
            await writer.drain()
            await asyncio.sleep(.35)
            cases = ["flip", "restore", "focus", "capability", "object"]
            if not detail:
                cases.append("pid")
            for case in cases:
                await button(True)
                start = await observe(start=True)
                assert start["detail"] == detail and start["held"] and start["glyph"] == "pause", start
                assert start["original"] and start["pid"] == 111 and start["focused"] and start["capable"]
                if case in ("flip", "restore"):
                    before = pixels(detail)
                    changed = await observe(playing=False)
                    assert changed["held"] and changed["glyph"] == "play" and changed["original"]
                    assert changed["capable"] and pixels(detail) != before
                    if case == "restore":
                        await observe(playing=True)
                elif case == "focus":
                    assert not (await observe(focus=False))["focused"]
                    await observe(focus=True)
                elif case == "capability":
                    assert not (await observe(capable=False))["capable"]
                    await observe(capable=True)
                elif case == "object":
                    assert not (await observe(replace=True))["original"]
                    await observe(replace=False)
                else:
                    await tv.event("active", spotifyPid=222)
                    assert (await observe())["pid"] == 222
                    await tv.event("active", spotifyPid=111)
                end = await observe()
                assert end["original"] and end["pid"] == 111 and end["playing"] == (case != "flip")
                assert end["focused"] and end["capable"] and end["detail"] == detail
                assert not end["pending"] and not tv.calls.read_text()
                await button(False)
                print(label, case, "same grab:", end["held"], "old delegate alive:", end["alive"], flush=True)
                if tv.calls.read_text():
                    stale.append((label, case, tv.calls.read_text().strip()))
                    tv.calls.write_text("")
                # A fresh stable click on the visible action should still work.
                await button(True)
                fresh = await observe()
                action = "play" if case == "flip" else "pause"
                assert fresh["glyph"] == action and not tv.calls.read_text()
                await button(False)
                await command(action)
                if case == "flip":
                    await observe(playing=True)
            if detail:
                # The capability loss moved keyboard choice to Open.
                await tv.keys("Left", "Return")
            else:
                await tv.keys("Up", "Right", "Return")
            await command("pause")
            if not detail:
                await tv.keys("Down")
        assert not tv.calls.read_text()
        assert not stale, stale
        print("Toggle: 11 interrupted releases, 11 deliberate clicks and two keyboard controls passed")
    finally:
        writer.close()
        await writer.wait_closed()


STUB = """
echo "$1 $2" >> calls
if [ -e reject ]; then exit 7; fi
if [ -p gate ]; then read -r line < gate; fi
exit 0
"""


def instrument(path, replay, *, outcome_replay=False):
    source = path.read_text()

    def after(anchor, extra):
        nonlocal source
        assert source.count(anchor) == 1, anchor
        source = source.replace(anchor, anchor + "\n" + extra)

    after("function musicAction(index) {", '        if (index === 2) console.log("Close selected")')
    after("function send(name, data = {}) {", '        if (name === "media.play") console.log("File selected")')
    after("            onStarted: {", '                if (command[1] === "media.play") console.log("File started")')
    after("pendingMedia = call", '            if (call.widgetCommand) console.log("Widget reserved")')
    after("mediaStarted = true", '                if (widgetCommand) console.log("Widget started")')
    after("if (mediaRetired) return", """
                if (widgetCommand) console.log("Widget exited", code, status)
                if (command[1] === "media.play") console.log("File exited", code, status)""")
    after("function eventReceived(e) {", """
        if (e.event === "inspect") {
            console.log("Client view", JSON.stringify({
                live: online && content.activeFocus && music === first && spotifyPid === 111,
                pending: !!pendingMedia, started: !!pendingMedia?.mediaStarted,
                running: !!pendingMedia?.running, detail: nowPlaying,
                firstFile: !!pendingMedia && pendingMedia.command[1] === "media.play" &&
                           JSON.parse(pendingMedia.command[2]).file === "A.mp4",
                fileFailure: message === "Playback request unconfirmed · Check playback before pressing OK again",
                failed: message === widgetFailure, ordinary: message === "Action unavailable",
                feedback: message, choice: playerView.choice, hint: toggleHint,
                specific: overlays.current?.text === "Playback result unknown · check the player"
            }))
            return
        }""")
    if outcome_replay:
        # Retain the completed failure only in a separate session. The old
        # exit is an injected signal, not another client or stdin command.
        after("id: root\n", "    property var oldToggle: null")
        after('root.message = mediaStarted && toggleFailure ? toggleFailure : "Action unavailable"', """
                if (toggleFailure && !root.oldToggle) { root.oldToggle = invocation; return }""")
        after("function eventReceived(e) {", """
        if (e.event === "replay") {
            const current = pendingMedia
            oldToggle.exited(7, 0)
            if (current && pendingMedia === current && current.mediaStarted && !message)
                console.log("Injected old exit ignored")
            return
        }""")
    if replay:
        # Only the second session keeps retired objects alive and replays signals.
        after("id: root\n", "    property var oldMedia: null\n    property var injectedStart: null")
        after("            onStarted: {", """
                if (invocation === root.injectedStart && command[1] === "media.play")
                    console.log("Injected file start")""")
        assert source.count("client.destroy()") == 1
        source = source.replace("client.destroy()", "oldMedia = client")
        after("call.mediaStartup.start()", """
            if (oldMedia) {
                const old = oldMedia, before = message
                old.mediaStartup.triggered()
                injectedStart = old
                old.started()
                injectedStart = null
                old.exited(0, 0)
                old.exited(7, 0)
                if (old.mediaStarted || !old.mediaRetired || pendingMedia !== call ||
                        message !== before || !call.mediaStartup.running || call.mediaStarted)
                    throw Error("retired signal changed replacement")
                console.log("Retired media ignored")
                oldMedia = null
            }""")
    path.write_text(source)


async def startup(tv, replay):
    root = tv.calls.parent
    tv.start("wtype", "-s", "90000")
    writer, move, click = await virtual_pointer(root, tv.env)
    client, missing = root / "visusctl", root / "absent"
    gate = root / "gate"

    def installed(value):
        if value:
            missing.rename(client)
        else:
            client.rename(missing)
        assert shutil.which("visusctl", path=tv.env["PATH"]) == (str(client) if value else None)

    def log():
        return (root / "log").read_text(errors="replace")

    def pixels(y):
        return subprocess.check_output(["grim", "-t", "ppm", "-g", f"90,{y} 1510x60", "-"], env=tv.env)

    async def press(x=1798, y=253):
        move(x, y)
        await writer.drain()
        await asyncio.sleep(.2)
        click(states=(1,))
        await writer.drain()
        await asyncio.sleep(.18)
        click(states=(0,))
        await writer.drain()
        await asyncio.sleep(.35)

    async def view(pending=False, started=False):
        count = log().count("Client view ")
        await tv.event("inspect")
        trace = log()
        assert trace.count("Client view ") == count + 1
        state = json.loads(trace.rsplit("Client view ", 1)[1].splitlines()[0])
        assert state["live"] and state["pending"] == pending and state["started"] == started, state
        assert state["running"] == started, state
        assert (root / "watches").read_text().splitlines() == ["ready"]
        assert not any(word in trace for word in ("TypeError", "ReferenceError", "Binding loop",
                                                  "Invalid Core event", "retired signal changed"))
        return state

    def counts(selected, reserved, starts, exits, commands):
        trace = log()
        actual = tuple(trace.count(label) for label in
                       ("Close selected", "Widget reserved", "Widget started", "Widget exited"))
        assert actual == (selected, reserved, starts, exits), actual
        lines = tv.calls.read_text().splitlines()
        assert len(lines) == len(commands)
        for line, command in zip(lines, commands):
            name, payload = line.split(" ", 1)
            assert name == "spotify.control" and json.loads(payload) == {"pid": 111, "command": command}

    try:
        prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0, textSize=100)
        await tv.event("snapshot", active="", spotifyPid=111, preferences=prefs)
        await tv.event("navigate", page="home")
        await view()
        blank = pixels(485)
        installed(False)
        await press()
        await view(pending=True)
        counts(1, 1, 0, 0, [])
        if replay:
            await tv.event("navigate", page="apps")
            await tv.event("navigate", page="home")
            await view()
            await press()
            await view(pending=True)
            assert log().count("Retired media ignored") == 1
            counts(2, 2, 0, 0, [])
        await asyncio.sleep(5.2)
        assert (await view())["failed"] and pixels(485) != blank
        installed(True)
        assert (await view())["failed"]
        counts(2 if replay else 1, 2 if replay else 1, 0, 0, [])
        if replay:
            await press()
            assert not (await view())["failed"]
            counts(3, 3, 1, 1, ["stop"])
            assert log().count("Retired media ignored") == 2
            print("Withdrawal and timeout: stale timer, start and exits ignored; one fresh Close")
            return

        (root / "reject").touch()
        await press()
        assert (await view())["ordinary"] and "Widget exited 7 0" in log()
        counts(2, 2, 1, 1, ["stop"])
        (root / "reject").unlink()

        # A real child has started. Its reply is not subject to the startup limit.
        os.mkfifo(gate)
        with gate.open("r+b", buffering=0) as release:
            await press()
            await view(pending=True, started=True)
            await asyncio.sleep(5.3)
            await press()
            assert not (await view(pending=True, started=True))["failed"]
            counts(4, 3, 2, 1, ["stop", "stop"])
            release.write(b"finish\n")
            await tv.wait_for(lambda: "Widget exited 0 0" in log())
        gate.unlink()
        await view()
        counts(4, 3, 2, 2, ["stop", "stop"])

        # Withdraw a failed start and replace it before its old deadline.
        installed(False)
        await press()
        await view(pending=True)
        await tv.event("navigate", page="apps")
        await tv.event("navigate", page="home")
        installed(True)
        await view()
        await press()
        await view()
        counts(6, 5, 3, 3, ["stop"] * 3)

        # The same client path serves Now Playing behind an opaque overlay.
        await press(1300, 245)
        assert (await view())["detail"]
        blank = pixels(932)
        installed(False)
        await press(981, 843)
        await view(pending=True)
        await asyncio.sleep(5.2)
        assert (await view())["failed"] and pixels(932) != blank
        counts(6, 6, 3, 3, ["stop"] * 3)
        installed(True)
        await press(981, 843)
        assert not (await view())["failed"]
        counts(6, 7, 4, 4, ["stop"] * 3 + ["pause"])
        print("Natural cleanup: missing Close, exit 7, delayed child, withdrawal and missing Pause passed")
    finally:
        writer.close()
        await writer.wait_closed()


async def outcome(tv, replay):
    """Started command with no reply. No Core, MPRIS or actual Spotify."""
    root = tv.calls.parent
    tv.start("wtype", "-s", "90000")
    reject = root / "reject"

    def log():
        return (root / "log").read_text(errors="replace")

    async def inspect(detail, pending=False):
        samples = log().count("Client view ")
        await tv.event("inspect")
        trace = log()
        assert trace.count("Client view ") == samples + 1
        state = json.loads(trace.rsplit("Client view ", 1)[1].splitlines()[0])
        assert state["live"] and state["detail"] == detail, state
        assert state["pending"] == state["started"] == state["running"] == pending, state
        assert not any(word in trace for word in ("TypeError", "ReferenceError", "Binding loop", "Invalid Core event"))
        return state

    def painted(detail):
        y = 932 if detail else 485
        frame = subprocess.check_output(["grim", "-t", "ppm", "-g", f"90,{y} 1510x60", "-"], env=tv.env)
        return frame.split(b"\n", 3)[-1].count(bytes.fromhex("c2eaff"))

    def counts(starts, failures, injected=0):
        trace = log()
        assert trace.count("Widget reserved") == trace.count("Widget started") == starts
        assert trace.count("Injected old exit ignored") == injected
        assert trace.count("Widget exited 7 0") == failures + injected
        assert not tv.calls.read_text()
        assert (root / "watches").read_text().splitlines() == ["ready"]

    prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0, textSize=100)
    await tv.event("snapshot", active="", spotifyPid=111, preferences=prefs)
    await tv.event("navigate", page="home")
    await tv.keys("Up", "Right")
    reject.touch()
    if replay:
        await tv.keys("Return")
        await tv.expect("spotify.control", {"pid": 111, "command": "pause"})
        assert (await inspect(False))["feedback"] == "Pause unconfirmed"
        # Another object with the same name and PID, then the original.
        await tv.event("fixture", replace=True)
        await tv.event("fixture", replace=False)
        assert not (await inspect(False))["feedback"]
        counts(1, 1)

        reject.unlink()
        gate = root / "gate"
        os.mkfifo(gate)
        with gate.open("r+b", buffering=0) as release:
            await tv.keys("Return")
            await tv.expect("spotify.control", {"pid": 111, "command": "pause"})
            await tv.event("replay")
            assert not (await inspect(False, pending=True))["feedback"]
            await tv.keys("Return")  # Still reserved, no second request.
            counts(2, 1, injected=1)
            release.write(b"finish\n")
            await tv.wait_for(lambda: "Widget exited 0 0" in log())
        gate.unlink()
        assert not (await inspect(False))["feedback"]
        reject.touch()
        await tv.keys("Right", "Return")
        await tv.expect("spotify.control", {"pid": 111, "command": "stop"})
        assert (await inspect(False))["ordinary"]
        counts(3, 2, injected=1)
        print("Same-PID return, old exit during fresh Pause, duplicate OK and unchanged Close passed", flush=True)
        return

    for detail, command in ((False, "pause"), (True, "play")):
        if detail:
            await tv.event("fixture", playing=False)
            await tv.keys("Left", "Return")
        before = await inspect(detail)
        if detail:
            assert before["choice"] == "playpause"
        blank = painted(detail)
        await tv.keys("Return")
        await tv.expect("spotify.control", {"pid": 111, "command": command})
        await tv.wait_for(lambda: log().count("Widget exited 7 0") == 1 + int(detail))
        after = await inspect(detail)
        ink = painted(detail)
        counts(1 + int(detail), 1 + int(detail))
        hint = "Choose Open Spotify to check" if detail else "Check via the track title → Open Spotify"
        assert after["feedback"] == command.title() + " unconfirmed"
        assert after["hint"] == after["feedback"] + " · " + hint
        assert blank == 0 and ink > 100, (detail, blank, ink)
        print(command, "started, exit 7, unconfirmed; label pixels", blank, ink, flush=True)

        reject.unlink()
        if not detail:
            await tv.keys("Left", "Return")  # Track title, not a second Pause.
        await tv.keys("Right")
        assert (await inspect(True))["choice"] == "open"
        await tv.keys("Return")
        await tv.expect("app.launch", {"id": "spotify"})
        assert not (await inspect(True))["feedback"]
        counts(1 + int(detail), 1 + int(detail))
        if not detail:
            await tv.keys("Escape")
            reject.touch()
    print("Both Open Spotify routes requested once each, no extra Play or Pause", flush=True)

    await tv.keys("Left")
    reject.touch()
    notice = dict(id="fixture", revision=1, type="media", focus=False, remainingMs=2800,
                  components=[], text="Playback result unknown · check the player")
    await tv.event("overlay", layers=dict(overlay=notice))
    await tv.keys("Return")
    await tv.expect("spotify.control", {"pid": 111, "command": "play"})
    shown = await inspect(True)
    assert shown["specific"] and shown["feedback"] == "Play unconfirmed"
    await tv.event("active", spotifyPid=222)
    await tv.event("active", spotifyPid=111)
    assert not (await inspect(False))["hint"]
    counts(3, 3)
    print("Specific Core notice retained; changed PID and return cleared local warning", flush=True)


async def file_startup(tv, replay):
    """Empty placeholder rows and the same inert visusctl. No Core or player."""
    root = tv.calls.parent
    tv.start("wtype", "-s", "90000")
    folder = root / "Videos"
    folder.mkdir()
    for name in ("A.mp4", "B.mp4"):
        (folder / name).touch()
    client, away = root / "visusctl", root / "absent"

    def installed(value):
        if value:
            away.rename(client)
        else:
            client.rename(away)
        assert shutil.which("visusctl", path=tv.env["PATH"]) == (str(client) if value else None)

    def log():
        return (root / "log").read_text(errors="replace")

    def pixels(box):
        return subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)

    async def selected(index):
        box = f"120,{410 + 110 * index} 1650x5"
        await tv.wait_for(lambda: pixels(box).count(bytes.fromhex("83f7d1")) > 3000)

    async def view():
        count = log().count("Client view ")
        await tv.event("inspect")
        trace = log()
        assert trace.count("Client view ") == count + 1
        assert (root / "watches").read_text().splitlines() == ["ready"]
        assert not any(word in trace for word in ("TypeError", "ReferenceError", "Binding loop",
                                                  "Invalid Core event", "retired signal changed"))
        return json.loads(trace.rsplit("Client view ", 1)[1].splitlines()[0])

    def counts(attempts, markers, exits=None, injected=0):
        trace = log()
        assert trace.count("File selected") == attempts
        # The entry observer also sees old.started() before the retirement guard.
        assert trace.count("Injected file start") == injected
        assert trace.count("File started") == len(markers) + injected
        assert trace.count("File exited") == (len(markers) if exits is None else exits)
        lines = tv.calls.read_text().splitlines()
        assert len(lines) == len(markers)
        for line, letter in zip(lines, markers):
            name, payload = line.split(" ", 1)
            assert name == "media.play" and json.loads(payload) == {"folder": "Videos", "file": letter + ".mp4"}

    prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0, textSize=100)
    await tv.event("snapshot", active="", spotifyPid=0, preferences=prefs)
    await tv.event("navigate", page="home")
    await tv.event("navigate", page="Videos")
    await selected(0)
    if replay:
        installed(False)
        await tv.keys("Return")
        assert (await view())["firstFile"]
        await tv.keys("Escape")
        assert not (await view())["pending"]
        await tv.event("navigate", page="Videos")
        await selected(0)
        await tv.keys("Down", "Return")
        b = await view()
        assert b["pending"] and not b["firstFile"] and not b["running"]
        await tv.event("active", active="jellyfin")
        assert not (await view())["pending"]
        await tv.event("active", active="")
        await selected(1)
        installed(True)
        counts(2, "", injected=1)
        await tv.keys("Return")
        assert not (await view())["pending"]
        counts(3, "B", injected=2)
        assert log().count("Retired media ignored") == 2
        print("Back and other app: stale timer, start and both exits ignored; one fresh B")
        return

    (root / "reject").touch()
    await tv.keys("Return")
    assert (await view())["ordinary"] and "File exited 7 0" in log()
    (root / "reject").unlink()
    await tv.keys("Down", "Return")
    assert not (await view())["pending"]
    counts(2, "AB")
    await tv.keys("Up")
    await selected(0)
    notice = "94,969 1400x60"
    blank = pixels(notice)
    installed(False)
    await tv.keys("Return")
    missing = await view()
    assert missing["firstFile"] and not missing["running"]
    installed(True)
    await tv.keys("Down")
    await selected(1)
    assert (await view())["firstFile"]  # selection did not transfer ownership
    await asyncio.sleep(4.2)
    warning = await view()
    changed = pixels(notice) != blank
    counts(3, "AB")
    await tv.keys("Return")
    fresh = await view()
    assert log().count("File started") == 3, ("fresh B after failed A", warning, fresh)
    assert warning["fileFailure"] and not warning["pending"] and changed
    assert not fresh["pending"] and not fresh["fileFailure"]
    counts(4, "ABB")

    # An active mpv can precede the reply. Its disappearance does not settle
    # the client either; a deliberate OK on the new row must still be blocked.
    gate = root / "gate"
    os.mkfifo(gate)
    with gate.open("r+b", buffering=0) as release:
        await tv.keys("Up", "Return")
        assert (await view())["running"]
        await tv.event("active", active="mpv")
        await asyncio.sleep(5.3)
        held = await view()
        assert held["started"] and held["running"] and held["firstFile"]
        await tv.event("active", active="")
        await selected(0)
        await tv.keys("Down", "Return")
        assert (await view())["firstFile"]
        counts(6, "ABBA", exits=3)
        release.write(b"finish\n")
        await tv.wait_for(lambda: log().count("File exited") == 4)
    gate.unlink()
    assert not (await view())["pending"]
    counts(6, "ABBA")

    # Even a failed start must not be retired while mpv covers the list.
    installed(False)
    await tv.keys("Return")
    assert (await view())["pending"]
    await tv.event("active", active="mpv")
    await asyncio.sleep(5.3)
    covered = await view()
    assert covered["pending"] and not covered["fileFailure"] and not covered["running"]
    installed(True)
    await tv.event("active", active="")
    await selected(1)
    back = await view()
    assert not back["pending"] and back["fileFailure"]
    counts(7, "ABBA")
    await tv.keys("Return")
    assert not (await view())["pending"]
    counts(8, "ABBAB")
    print("File startup: ordinary failure, missing A, fresh B, held child, mpv cover and return passed")


require_private()
with TemporaryDirectory() as directory:
    dashboard = Path(directory)
    prepare(dashboard)
    with patch("visus_wayland.DASHBOARD", dashboard):
        if sys.argv[1:] == ["--outcome"]:
            for replay in (False, True):
                if replay:
                    prepare(dashboard)
                instrument(dashboard / "shell.qml", False, outcome_replay=replay)
                run(lambda tv: outcome(tv, replay), STUB)
        elif sys.argv[1:] in (["--startup"], ["--file-startup"]):
            trial = startup if sys.argv[1] == "--startup" else file_startup
            for replay in (False, True):
                shell = dashboard / "shell.qml"
                if replay:
                    prepare(dashboard)
                instrument(shell, replay)
                run(lambda tv: trial(tv, replay), STUB)
        else:
            assert not sys.argv[1:]
            run(lambda tv: check(tv, opening=True))
            run(check)
