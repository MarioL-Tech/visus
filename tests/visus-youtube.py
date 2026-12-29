"""Apps-only YouTube destination. No browser, native client, or Core service."""
import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run, virtual_pointer, wait_for_dock


HINT = "FlowTube unavailable  ·  OK for options"

# Intercept only the command client, not the chooser or its exit handling.
REPLIES = """
if [ -f launch-result ]; then
    read -r code < launch-result
    echo "$1 $2" >> calls
    exit "$code"
fi
"""


# Inspect actual text and geometry as well as dispatch. The observer never
# activates the choice. Only keys and the private pointer do that.
OBSERVE = """
        if (e.event === "inspect") {
            const labels = []
            function visit(item) {
                if (!item.visible) return
                if (item instanceof Text && item.text && item.textFormat !== Text.RichText) {
                    const p = item.mapToItem(content, 0, 0)
                    labels.push([item.text, item.truncated, p.x, p.y, item.width, item.height])
                }
                for (const child of item.children) visit(child)
            }
            visit(youtubeChoice.visible ? youtubeChoice : content)
            console.log("CHOICE_OBS", JSON.stringify({
                page, row, selected, online, labels, preference:youtubeChoice.preference,
                opened:youtubeChoice.visible, cursor:youtubeChoice.cursor, pending:!!launchRequest
            }))
            return
        }
"""


def prepare(root, installed):
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DASHBOARD / name, root / name)
    # No media backend or output controls in the fixture.
    for name in ("SpotifyWidget.qml", "NowPlaying.qml", "shell.qml"):
        path = root / name
        source = path.read_text().replace("import Quickshell.Services.Mpris", "")
        source = source.replace("MprisPlaybackState.Paused", "2").replace("MprisPlaybackState.Stopped", "0")
        source = source.replace("Mpris.players.values", "[]")
        assert "Mpris" not in source
        path.write_text(source)
    shell = root / "shell.qml"
    source = shell.read_text().replace("import Quickshell.Services.Pipewire", "")
    source = source.replace("Pipewire.nodes.values", "[]").replace("Pipewire.defaultAudioSink", "null")
    source = source.replace("Pipewire.preferredDefaultAudioSink = entry.node", 'throw Error("unexpected output")')
    source = source.replace("LC_ALL=C exec wpctl get-volume @DEFAULT_AUDIO_SINK@", "echo unavailable")
    source = source.replace("function eventReceived(e) {", "function eventReceived(e) {" + OBSERVE, 1)
    assert "Pipewire" not in source and "wpctl" not in source
    shell.write_text(source)
    choice = root / "YouTubeChoice.qml"
    disabled = "readonly property var flowClient: null"
    assert choice.read_text().count(disabled) == 1
    if installed:
        # The shipped source has no path to this stand-in.
        choice.write_text(choice.read_text().replace(disabled, """
            readonly property QtObject flowClient: QtObject {
                property int attempts: 0
                function open() {
                    if (++attempts === 1) { console.log("FLOW_MARKER"); return true }
                    console.log("FLOW_REFUSED")
                    return false
                }
            }
        """))


async def check(tv, setting, installed, layout):
    preference = setting or "flowtube"
    label = {"flowtube": "FlowTube", "official": "Official", "ask": "Ask every time"}.get(preference, "Check setting")
    prefs = dict(homeLayout=layout, animations=False, wallpaper="solid", saver=0, timeout=0,
                 textSize=100, appsYouTube="official" if preference != "official" else "ask")
    root = tv.calls.parent
    tv.start("wtype", "-s", "90000")
    writer, move, click = await virtual_pointer(root, tv.env)
    native = refused = samples = 0

    def trace():
        return (root / "log").read_text(errors="replace")

    def quiet():
        assert not tv.calls.read_text(), tv.calls.read_text()
        assert trace().count("FLOW_MARKER") == native
        assert trace().count("FLOW_REFUSED") == refused

    async def observe(opened, *titles):
        nonlocal samples
        await tv.event("inspect")
        samples += 1
        rows = [json.loads(line.split("CHOICE_OBS ", 1)[1]) for line in trace().splitlines() if "CHOICE_OBS " in line]
        assert len(rows) == samples, (samples, len(rows))
        item = rows[-1]
        assert item["preference"] == preference and item["opened"] == opened, (preference, opened, item)
        for text in titles:
            assert any(name == text and not cut and x >= 0 and y >= 0 and x + w <= 1920 and y + h <= 1080
                       for name, cut, x, y, w, h in item["labels"]), (text, item)
        return item

    async def pointer(x, y, states=(1, 0)):
        move(x, y)
        await writer.drain()
        await asyncio.sleep(.2)
        click(states=states)
        await writer.drain()
        await asyncio.sleep(.35)

    async def snapshot():
        await tv.event("snapshot", preferences=prefs, active="", spotifyPid=0, remoteEnabled=True)

    async def official():
        await tv.expect("app.launch", {"id": "youtube"})
        quiet()

    def painted():
        frame = subprocess.check_output(["grim", "-t", "ppm", "-g", "94,1007 1100x50", "-"], env=tv.env)
        return frame.count(bytes.fromhex("c2eaff")) > 50

    async def grid(feedback=None):
        footer = feedback or (HINT if preference == "flowtube" and not installed else None)
        item = await observe(False, "YouTube", label, *([footer] if footer else []))
        assert (item["page"], item["row"], item["selected"]) == ("apps", 1, 1)
        assert any(row[0] == HINT for row in item["labels"]) == (footer == HINT)
        assert not item["pending"]
        if footer:
            await tv.wait_for(painted)
        quiet()

    async def review():
        title = "Check YouTube setting" if setting == "invalid" else (
            "Open with" if installed else "FlowTube unavailable")
        item = await observe(True, title, "Back", "Official YouTube", "Choose for this launch only")
        assert item["cursor"] == 0
        quiet()

    async def fallback():
        # Back out even after highlighting Official. No implicit handoff.
        await tv.keys("Down")
        assert (await observe(True, "Official YouTube"))["cursor"] == 1
        await tv.keys("Escape")
        await grid()
        await tv.keys("Left")
        assert not any(row[0] == HINT for row in (await observe(False))["labels"])
        await tv.wait_for(lambda: not painted())
        await tv.keys("Right")
        await grid()

        # Only a fresh explicit choice may issue each request. The error
        # has priority over the grid hint; leaving Apps clears the notice.
        for code, feedback in ((42, "App not installed. Check Settings → Applications."),
                               (1, "Action unavailable"), (0, None)):
            (root / "launch-result").write_text(f"{code}\n")
            await tv.keys("Return")
            await review()
            await tv.keys("Down")
            assert (await observe(True, "Official YouTube"))["cursor"] == 1
            quiet()
            await tv.keys("Return")
            await official()
            await grid(feedback)
            if not code:
                # Fictional watch transition only, not a playback receipt.
                await tv.event("active", active="youtube")
                await tv.event("active", active="")
            await tv.keys("Escape")
            assert (await observe(False))["page"] == "home"
            await tv.keys("Return", "Right")
            await grid()
        await tv.keys("Return")
        await review()
        print("Unavailable: cancel, Official exits 42/1/0, fresh Apps visits and Back-first passed", flush=True)

    try:
        await snapshot()
        await tv.event("navigate", page="home")
        if layout == "dock":
            await wait_for_dock(tv)
            await tv.keys("Right", "Return")
            await official()
            await tv.keys(*(["Right"] * 5), "Return")
        else:
            await tv.keys("Down", "Right", "Return")
            await official()
            await tv.keys("Up", "Right", "Right", "Return")
        await tv.keys("Right")
        await grid()
        await tv.event("preferences", preferences=prefs)
        await tv.keys("Return")
        if preference == "official":
            await official()
        elif preference == "flowtube" and installed:
            native += 1
            await grid()
            # A refused fictional handoff must not launch official YouTube.
            await tv.keys("Return")
            refused += 1
            await grid()
        else:
            await review()
            await tv.keys("Escape")
            await grid()
            await pointer(740, 420)
            await review()
            await tv.keys("Return")  # Back first, not an implicit launch
            await grid()
            await tv.keys("Return", "Down")
            if installed:
                await tv.keys("Down")
            await tv.keys("Return")
            await official()
            await grid()
            await tv.keys("Return")
            await review()  # One-off never becomes the default.
            if setting is None:
                await fallback()
            if installed:
                await tv.keys("Down", "Return")
                native += 1
                await grid()
                await tv.keys("Return")
                await review()
            if setting == "ask" and not installed:
                await tv.keys("Down")
                await tv.event("active", active="mpv")
                await tv.event("active", active="")
                await grid()
                await tv.keys("Return")
                await review()
                await tv.reconnect()
                await snapshot()
                await grid()
                await tv.keys("Return")
                await review()
                await tv.keys("Home")
                await tv.expect("app.home", {})
            else:
                await tv.keys("Escape")
        await grid()
        assert not any(key in trace() for key in ("ReferenceError", "TypeError", "Binding loop", "Invalid Core event"))
        print("Apps YouTube", setting, installed, layout, "native markers", native, "refused", refused, flush=True)
    finally:
        writer.close()
        await writer.wait_closed()


def trial(setting, installed, layout):
    require_private()
    spawn = subprocess.Popen

    def session(argv, *args, **kwargs):
        if argv[0] == "qs" and setting is not None:
            kwargs["env"] = dict(kwargs["env"], VISUS_APPS_YOUTUBE=setting)
        return spawn(argv, *args, **kwargs)

    with TemporaryDirectory() as directory:
        root = Path(directory)
        prepare(root, installed)
        with patch("visus_wayland.DASHBOARD", root), patch("subprocess.Popen", session):
            run(lambda tv: check(tv, setting, installed, layout), replies=REPLIES)


async def gestures(tv):
    """Distinguish a real inherited OK from taps, and option presses from grid clicks."""
    root = tv.calls.parent
    tv.start("wtype", "-s", "45000")
    writer, move, click = await virtual_pointer(root, tv.env)
    log = root / "log"

    def trace():
        return log.read_text(errors="replace")

    async def inspect(opened):
        await tv.event("inspect")
        row = json.loads(trace().rsplit("CHOICE_OBS ", 1)[1].splitlines()[0])
        assert row["opened"] == opened and row["preference"] == "flowtube", row
        assert row["page"] == "apps" and row["selected"] == 1
        assert not tv.calls.read_text(), tv.calls.read_text()
        if opened:
            assert row["cursor"] == 0
            labels = {text: (x, y, w, h) for text, cut, x, y, w, h in row["labels"] if not cut}
            assert "FlowTube unavailable" in labels and "Back" in labels
            x, y, w, h = labels["Official YouTube"]
            return int(x + w / 2), int(y + h / 2)

    async def press(point):
        move(*point)
        await writer.drain()
        await asyncio.sleep(.2)
        click(states=(1,))
        await writer.drain()
        await asyncio.sleep(.3)

    async def release():
        click(states=(0,))
        await writer.drain()
        await asyncio.sleep(.45)

    try:
        await tv.event("snapshot", preferences=dict(homeLayout="classic", animations=False,
                       wallpaper="solid", textSize=80, saver=0, timeout=0), active="", spotifyPid=0)
        await tv.event("navigate", page="apps")
        await tv.keys("Right")
        await inspect(False)
        held = await asyncio.create_subprocess_exec(
            "wtype", "-s", "150", "-P", "Return", "-s", "1400", "-p", "Return", "-s", "100", env=tv.env)
        assert await held.wait() == 0
        repeats = trace().count("chooser-repeat 0")
        assert repeats > 0 and trace().count("chooser-repeat") == repeats
        point = await inspect(True)
        await press(point)
        assert trace().count("option-press Official YouTube") == 1
        await tv.event("active", active="mpv")
        await tv.event("active", active="")
        await inspect(False)
        await tv.keys("Return")
        assert await inspect(True) == point
        await release()
        assert await inspect(True) == point
        assert "option-press Back" not in trace()
        await press(point)
        assert trace().count("option-press Official YouTube") == 2 and not tv.calls.read_text()
        await release()
        await tv.expect("app.launch", {"id": "youtube"})
        await inspect(False)
        await tv.keys("Return")
        await inspect(True)
        await tv.keys("Escape")
        await inspect(False)
        assert not any(key in trace() for key in ("ReferenceError", "TypeError", "Binding loop", "Invalid Core event"))
        print(repeats, "inherited OK repeats on Back, interrupted and fresh Official pointer passed", flush=True)
    finally:
        writer.close()
        await writer.wait_closed()


def gesture_trial():
    require_private()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        prepare(root, False)
        choice = root / "YouTubeChoice.qml"
        # Observe the actual event flags and press recipient only in this copy.
        source = choice.read_text().replace("function keyPress(event) {", """function keyPress(event) {
            if (event.isAutoRepeat && event.key === Qt.Key_Return) console.log("chooser-repeat", cursor)""")
        choice.write_text(source.replace("onPressed: armed = true", """onPressed: {
                    console.log("option-press", option.modelData)
                    armed = true
                }"""))
        with patch("visus_wayland.DASHBOARD", root):
            run(gestures)


if sys.argv[1:] not in ([], ["--gestures"]):
    raise SystemExit("usage: visus-youtube.py [--gestures]")
if not sys.argv[1:]:
    trial(None, False, "classic")
    trial("ask", False, "dock")
    trial("official", False, "classic")
    trial("flowtube", True, "dock")
    trial("ask", True, "classic")
    trial("invalid", False, "dock")
gesture_trial()
