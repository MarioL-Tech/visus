"""Home Open and Play/Pause press ownership. Private pointer, fictional players only."""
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


def instrument(path, replay):
    source = path.read_text()

    def after(anchor, extra):
        nonlocal source
        assert source.count(anchor) == 1, anchor
        source = source.replace(anchor, anchor + "\n" + extra)

    after("function musicAction(index) {", '        if (index === 2) console.log("Close selected")')
    after("if (media) pendingMedia = call", '        if (call.widgetCommand) console.log("Widget reserved")')
    after("widgetStarted = true", '                console.log("Widget started")')
    after("if (widgetRetired) return", '                if (widgetCommand) console.log("Widget exited", code, status)')
    after("function eventReceived(e) {", """
        if (e.event === "inspect") {
            console.log("Client view", JSON.stringify({
                live: online && content.activeFocus && music === first && spotifyPid === 111,
                pending: !!pendingMedia, started: !!pendingMedia?.widgetStarted,
                running: !!pendingMedia?.running, detail: nowPlaying,
                failed: message === widgetFailure, ordinary: message === "Action unavailable"
            }))
            return
        }""")
    if replay:
        # Only the second session keeps retired objects alive and replays signals.
        after("id: root\n", "    property var oldWidget: null")
        assert source.count("client.destroy()") == 1
        source = source.replace("client.destroy()", "oldWidget = client")
        after("if (call.widgetCommand) call.widgetStartup.start()", """
        if (oldWidget && call.widgetCommand) {
            const old = oldWidget, before = message
            old.widgetStartup.triggered()
            old.started()
            old.exited(0, 0)
            old.exited(7, 0)
            if (old.widgetStarted || !old.widgetRetired || pendingMedia !== call ||
                    message !== before || !call.widgetStartup.running || call.widgetStarted)
                throw Error("retired signal changed replacement")
            console.log("Retired widget ignored")
            oldWidget = null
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
            assert log().count("Retired widget ignored") == 1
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
            assert log().count("Retired widget ignored") == 2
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


require_private()
with TemporaryDirectory() as directory:
    dashboard = Path(directory)
    prepare(dashboard)
    with patch("visus_wayland.DASHBOARD", dashboard):
        if sys.argv[1:] == ["--startup"]:
            for replay in (False, True):
                shell = dashboard / "shell.qml"
                if replay:
                    prepare(dashboard)
                instrument(shell, replay)
                run(lambda tv: startup(tv, replay), STUB)
        else:
            assert not sys.argv[1:]
            run(lambda tv: check(tv, opening=True))
            run(check)
