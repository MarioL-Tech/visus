"""Home Close press ownership. Fictional players, private pointer, no media service."""
import asyncio
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run, virtual_pointer


# Substitute only the sources of player and audio data in a disposable shell.
# Keep the real widget, PID lookup, focus rules, event handling and command path.
PLAYERS = """
    component Fictional: QtObject {
        required property string dbusName
        required property string trackTitle
        readonly property string trackArtist: "Private fixture"
        readonly property bool canTogglePlaying: false
        readonly property bool lengthSupported: false
        readonly property bool isPlaying: false
        readonly property int playbackState: MprisPlaybackState.Stopped
        signal trackChanged()
        signal positionChanged()
    }
    Fictional { id: first; dbusName: "org.mpris.MediaPlayer2.chromium.instance111"; trackTitle: "A" }
    Fictional { id: other; dbusName: "org.mpris.MediaPlayer2.chromium.instance222"; trackTitle: "B WWWWWWW" }
    Fictional { id: replacement; dbusName: first.dbusName; trackTitle: other.trackTitle }
    property var fixtures: [first, other]
"""
EVENT = """
        if (e.event === "fixture") {
            if (e.players) fixtures = e.players.map(i => [first, other, replacement][i])
            if (e.rename !== undefined) first.trackTitle = e.rename ? other.trackTitle : "A"
            if (e.focus !== undefined) {
                if (e.focus) content.forceActiveFocus()
                else spare.forceActiveFocus()
                console.log("fixture focus", content.activeFocus)
            }
            return
        }
"""


def prepare(root):
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DASHBOARD / name, root / name)
    shell = root / "shell.qml"
    source = shell.read_text().replace("import Quickshell.Services.Pipewire", "")
    source = source.replace("Pipewire.nodes.values", "[]").replace("Pipewire.defaultAudioSink", "null")
    source = source.replace("Pipewire.preferredDefaultAudioSink = entry.node", 'throw Error("unexpected output")')
    source = source.replace("LC_ALL=C exec wpctl get-volume @DEFAULT_AUDIO_SINK@", "echo unavailable")
    source = source.replace("ShellRoot {", "ShellRoot {" + PLAYERS, 1)
    source = source.replace("Mpris.players.values", "fixtures")
    source = source.replace("function eventReceived(e) {", "function eventReceived(e) {" + EVENT, 1)
    source = source.replace("id: window\n", "id: window\n        Item { id: spare }\n", 1)
    assert not any(token in source for token in ("Pipewire", "wpctl", "Mpris."))
    shell.write_text(source)


async def check(tv):
    root = tv.calls.parent
    tv.start("wtype", "-s", "90000")
    writer, move, click = await virtual_pointer(root, tv.env)

    def pixels(box):
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)
        return ppm.split(b"\n", 3)[-1]

    def title():
        return pixels("1333,193 282x39")

    def bright(rgb):
        return sum(min(rgb[i:i+3]) >= 232 for i in range(0, len(rgb), 3))

    def quiet(stage):
        assert not tv.calls.read_text(), (stage, tv.calls.read_text())

    async def press():
        move(1798, 253)
        await writer.drain()
        await asyncio.sleep(.2)
        click(states=(1,))
        await writer.drain()
        await asyncio.sleep(.2)
        quiet("press")

    async def release():
        click(states=(0,))
        await writer.drain()
        await asyncio.sleep(.55)

    async def stop(pid):
        await tv.expect("spotify.control", {"pid": pid, "command": "stop"})

    try:
        prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0, textSize=100)
        await tv.event("snapshot", active="", spotifyPid=111, preferences=prefs)
        await tv.event("navigate", page="home")
        await tv.wait_for(lambda: 15 < bright(title()) < 400)
        a = title()
        icon = pixels("1756,210 38x38")
        assert bright(icon) > 10
        for change in ("replace", "restore", "absent", "object", "focus", "menu", "watch", "outside"):
            await tv.event("active", spotifyPid=111)
            await tv.wait_for(lambda: title() == a)
            await press()
            pid = 111
            if change in ("replace", "restore", "absent"):
                pid = 0 if change == "absent" else 222
                await tv.event("active", spotifyPid=pid)
                await tv.wait_for(lambda: bright(title()) > 1000 if pid else bright(title()) == 0)
                if change != "replace":
                    pid = 111
                    await tv.event("active", spotifyPid=pid)
            elif change == "object":
                # Different player object at the very same PID, then restore.
                await tv.event("fixture", players=[2, 1])
                await tv.wait_for(lambda: bright(title()) > 1000)
                await tv.event("fixture", players=[0, 1])
            elif change == "focus":
                for focused in (False, True):
                    await tv.event("fixture", focus=focused)
                    marker = "fixture focus " + str(focused).lower()
                    await tv.wait_for(lambda: marker in (root / "log").read_text(errors="replace"))
            elif change == "menu":
                before = pixels("1400,500 300x80")
                panel = dict(id="menu", revision=1, type="ui", focus=True, remainingMs=20000,
                             components=[dict(kind="grid", id="buttons", items=["Home", "Settings"])])
                await tv.event("overlay", layers=dict(overlay=panel, handset=["home", "settings"]))
                await tv.wait_for(lambda: pixels("1400,500 300x80") != before)
                await tv.event("overlay", layers=dict(overlay=None))
                await tv.wait_for(lambda: pixels("1400,500 300x80") == before)
            elif change == "watch":
                await tv.reconnect()
                await tv.event("snapshot", active="", spotifyPid=111, preferences=prefs)
            else:
                move(1100, 253)
                await writer.drain()
                await asyncio.sleep(.2)
            if pid == 111:
                await tv.wait_for(lambda: title() == a)
            assert pixels("1756,210 38x38") == icon
            quiet(change)
            await release()
            quiet(change)
            await press()
            await release()
            await stop(pid)
            print("Interrupted press ignored; fresh Close recorded:", change, pid, flush=True)

        # A track title change isn't a different player.
        await press()
        await tv.event("fixture", rename=True)
        await tv.wait_for(lambda: bright(title()) > 1000)
        quiet("metadata")
        await release()
        await stop(111)
        # Close also works without a matching metadata source.
        await tv.event("fixture", players=[])
        await tv.wait_for(lambda: bright(title()) < 1000)
        await press()
        await release()
        await stop(111)
        await tv.keys("Up", "Right", "Return")
        await stop(111)
        quiet("keyboard")
        print("Metadata, no matching player and keyboard Close recorded once each")
    finally:
        writer.close()
        await writer.wait_closed()


require_private()
with TemporaryDirectory() as directory:
    dashboard = Path(directory)
    prepare(dashboard)
    with patch("visus_wayland.DASHBOARD", dashboard):
        run(check)
