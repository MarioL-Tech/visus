"""Replay temporary systeminfo results through a private, fictional dashboard watch."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run


require_private()
spec = importlib.util.spec_from_file_location("fixture_systeminfo", DASHBOARD.parent / "core/systeminfo.py")
system = importlib.util.module_from_spec(spec)
spec.loader.exec_module(system)
prefs = dict(homeLayout="classic", animations=False, wallpaper="solid",
             saver=0, timeout=0, textSize=100, saverMusic=True)


def results(case):
    with TemporaryDirectory() as td, patch.object(system, "CONFIG", Path(td)):
        path = Path(td) / "appearance.json"
        path.write_text(json.dumps(prefs))
        monitor = dict(name="Fixture", width=1920, height=1080, refreshRate=60,
                       scale=1, availableModes=["1920x1080@60.00Hz"])
        reads, events, queued = [], [], []
        failure = RuntimeError("Injected post-save monitor error")

        def fake(*argv):
            assert argv == ("hyprctl", "-j", "monitors")
            reads.append(json.loads(path.read_text())["homeLayout"])
            if len(reads) == 2 and case != "control":
                raise failure
            return json.dumps([monitor])

        with patch.object(system, "_run", fake), patch.object(system, "_save", wraps=system._save) as save:
            before = system.handle("display", {})
            try:
                system.handle("setDisplay", {"homeLayout": "dock"}, recover=lambda *args: queued.append(args))
            except RuntimeError as err:
                assert err is failure and case != "control"
                system.publish_recovery(*queued.pop(), events.append)
            else:
                assert case == "control"
                events.append(system.preferences())
            assert not queued and events == [dict(prefs, homeLayout="dock")]
            refreshed = system.handle("display", {})
            assert reads == ["classic", "dock", "dock"] and not system._pending
            save.assert_called_once_with("appearance.json", events[0])
            if case == "newer":
                # Another writer after the periodic display read, before its reply.
                system.handle("setDisplay", {"homeLayout": "classic"})
                events.append(system.preferences())
                assert events[1] == prefs and save.call_count == 2
            return before, refreshed, events


OBS = """
        if (e.event === "inspect") {
            const values = []
            function visit(item) {
                if (!item.visible) return
                if (item instanceof Text && ["Classic","Dock","Home layout","Watch","Media"].includes(item.text)) {
                    const p = item.mapToItem(content, 0, 0)
                    values.push([item.text, Math.round(p.x), Math.round(p.y)])
                }
                for (const child of item.children) visit(child)
            }
            visit(content)
            console.log("LAYOUT_OBS", JSON.stringify({page, dock, layout:Appearance.homeLayout, values,
                notice:wireless.item?.notice, saved:wireless.item?.snapshot?.homeLayout}))
            return
        }
"""


def prepare(root):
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
    source = source.replace("function eventReceived(e) {", "function eventReceived(e) {" + OBS, 1)
    assert "Pipewire" not in source and "wpctl" not in source
    shell.write_text(source)


def stub(before, refreshed, case):
    ok = "echo '" + json.dumps(refreshed) + "'; exit 0"
    error = """echo '{"error":"Operation failed or unavailable"}'; exit 1"""
    return """
case "$1" in
system.display)
    echo "$1 $2" >> calls
    if [ -e wrote ]; then
        touch refreshing
        read -r release < gate
        """ + ok + """
    fi
    echo '""" + json.dumps(before) + """'
    exit 0 ;;
system.setDisplay)
    echo "$1 $2" >> calls
    touch wrote
    """ + (ok if case == "control" else error) + """ ;;
esac
"""


async def panel(tv, case, events):
    root = tv.calls.parent
    gate = root / "gate"
    os.mkfifo(gate)
    writer = os.open(gate, os.O_RDWR | os.O_NONBLOCK)
    tv.stack.callback(os.close, writer)
    tv.start("wtype", "-s", "35000")

    def mint(box):
        data = subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)
        return data.count(bytes.fromhex("83f7d1"))

    async def observe():
        await tv.event("inspect")
        log = (root / "log").read_text(errors="replace")
        assert not any(key in log for key in ("ReferenceError", "TypeError", "Binding loop", "Invalid Core event"))
        return json.loads(log.rsplit("LAYOUT_OBS ", 1)[1].splitlines()[0])

    await tv.event("snapshot", active="", spotifyPid=0, preferences=prefs)
    await tv.event("navigate", page="settings")
    await tv.keys("Return")
    await tv.wait_for(lambda: tv.calls.stat().st_size > 0)
    await tv.keys("Down", "Down", "Down", "Down")
    first = await observe()
    assert first["saved"] == first["layout"] == "classic"
    await tv.keys("Return")
    await tv.wait_for((root / "wrote").exists)
    await tv.event("preferences", preferences=events[0])
    reply = await observe()
    assert reply["layout"] == "dock" and bool(reply["notice"]) == (case != "control")
    await tv.wait_for((root / "refreshing").exists)
    if case == "newer":
        await tv.event("preferences", preferences=events[1])
        assert (await observe())["layout"] == "classic"
    os.write(writer, b"go\n")
    await asyncio.sleep(.35)
    latest = await observe()
    assert latest["saved"] == "dock" and not latest["notice"]
    assert any(v[0] == "Dock" for v in latest["values"])
    await tv.keys("Escape", "Escape")
    home = await observe()
    classic = mint("130,585 42x24")
    dock = mint("137,948 158x8")
    assert home["page"] == "home" and not home.get("saved")
    assert (classic > 500) != (dock > 250) and home["dock"] == (dock > 250) == (case != "newer")
    assert latest["layout"] == home["layout"] == events[-1]["homeLayout"]
    assert tv.calls.read_text().splitlines() == [
        "system.display {}", 'system.setDisplay {"homeLayout":"dock"}', "system.display {}"]
    assert (root / "watches").read_text().splitlines() == ["ready"]
    print(case, "one dashboard write; panel Dock, Home", home["layout"], "mint", classic, dock, flush=True)


for case in ("failure", "control", "newer"):
    before, refreshed, events = results(case)
    with TemporaryDirectory() as directory:
        dashboard = Path(directory)
        prepare(dashboard)
        with patch("visus_wayland.DASHBOARD", dashboard):
            run(lambda tv: panel(tv, case, events), stub(before, refreshed, case))
