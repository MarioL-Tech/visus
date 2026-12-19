"""Offline dashboard regression. Requires dbus-next, dbus-daemon, sway, qs, grim and wtype."""
import argparse
import asyncio
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile

from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = (ROOT / "machines/visus" if (ROOT / "machines/visus").exists() else ROOT / "visus") / "dashboard"
PLAYER = "org.mpris.MediaPlayer2.Player"
PATH = "/org/mpris/MediaPlayer2"
PROPS = "org.freedesktop.DBus.Properties"


async def player(address, pid):
    bus = await MessageBus(bus_address=address).connect()
    props = {
        "PlaybackStatus": Variant("s", "Playing"),
        "Position": Variant("x", 0),
        "Metadata": Variant("a{sv}", {"xesam:title": Variant("s", f"Test track {pid} " * 12)}),
        **{name: Variant("b", True) for name in ("CanControl", "CanPlay", "CanPause")},
    }

    def handle(msg):
        if msg.message_type != MessageType.METHOD_CALL or msg.interface != PROPS:
            return
        values = props if msg.body[0] == PLAYER else {"Identity": Variant("s", "Fixture")}
        if msg.member == "GetAll":
            return Message.new_method_return(msg, "a{sv}", [values])
        if msg.member == "Get" and msg.body[1] in values:
            return Message.new_method_return(msg, "v", [values[msg.body[1]]])

    bus.add_message_handler(handle)
    await bus.request_name(f"org.mpris.MediaPlayer2.chromium.instance{pid}")

    def toggle(enabled):
        changes = {k: Variant("b", enabled) for k in ("CanPlay", "CanPause")}
        props.update(changes)
        bus.send(Message.new_signal(PATH, PROPS, "PropertiesChanged", "sa{sv}as", [PLAYER, changes, []]))

    return bus, toggle


async def run(root, stack, idle):
    env = dict(PATH=f"{root}:{os.environ['PATH']}", HOME=str(root), XDG_RUNTIME_DIR=str(root),
               WLR_BACKENDS="headless", WLR_RENDERER="pixman", QT_QPA_PLATFORM="wayland",
               QT_QUICK_BACKEND="software", DBUS_SYSTEM_BUS_ADDRESS=f"unix:path={root}/no-system",
               DBUS_SESSION_BUS_ADDRESS=f"unix:path={root}/bus", LANG="C.UTF-8")
    log = stack.enter_context((root / "log").open("w"))

    def start(*args):
        process = subprocess.Popen(args, cwd=root, env=env, stdout=log, stderr=log)
        stack.callback(process.wait)
        stack.callback(process.terminate)
        return process

    async def wait_for(check):
        for _ in range(100):
            if check():
                return
            await asyncio.sleep(.05)
        raise AssertionError(f"Timed out at {check.__name__}")

    for name, body in {
        "nmcli": "echo connected",
        "wpctl": "echo 'Volume: 0.63'",
        "hyprctl": "exit 1",
        "visusctl": """if [ "$1" = watch ]; then
    echo ready >> watches
    exec cat events
fi
echo "$1 $2" >> calls""",
    }.items():
        file = root / name
        file.write_text("#!/bin/sh\n" + body + "\n")
        file.chmod(0o700)
    calls = root / "calls"
    calls.touch()
    os.mkfifo(root / "events")
    (root / "config").write_text("output * mode 1920x1080\nxwayland disable\n")
    start("dbus-daemon", "--session", "--nofork", "--address=" + env["DBUS_SESSION_BUS_ADDRESS"])
    start("sway", "-c", str(root / "config"))
    await wait_for(lambda: (root / "bus").exists() and any(p.is_socket() for p in root.glob("wayland-*")))
    env["WAYLAND_DISPLAY"] = next(p.name for p in root.glob("wayland-*") if p.is_socket())
    for pid in (111, 222):
        bus, toggle = await player(env["DBUS_SESSION_BUS_ADDRESS"], pid)
        stack.callback(bus.disconnect)
    start("qs", "--path", str(DASHBOARD / "shell.qml"))
    await wait_for(lambda: (root / "watches").exists())

    def connect():
        return stack.enter_context((root / "events").open("w", buffering=1))

    events = connect()

    async def event(name, **fields):
        print(json.dumps(dict(event=name, **fields)), file=events)
        await asyncio.sleep(.35)

    async def keys(*names):
        for name in names:
            proc = await asyncio.create_subprocess_exec("wtype", "-s", "90", "-k", name, "-s", "100", env=env)
            assert await proc.wait() == 0
        await asyncio.sleep(.15)

    async def focus(index):
        # Check actual mint focus in the widget, away from glyphs and text.
        def matches():
            ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "1228,170 604x118", "-"], env=env)
            rgb = ppm[-604 * 118 * 3:]
            selected = [i for i, x in enumerate((28, 425, 519))
                        if rgb[3*(31*604+x):3*(31*604+x)+3] == bytes.fromhex("83f7d1")]
            return selected == ([] if index is None else [index])
        await wait_for(matches)

    async def expect(action, data):
        await wait_for(lambda: calls.stat().st_size)
        name, payload = calls.read_text().strip().split(" ", 1)
        assert (name, json.loads(payload)) == (action, data), (name, payload)
        calls.write_text("")

    prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0)
    if idle:
        prefs["saver"] = 1
    await event("snapshot", preferences=prefs, spotifyPid=0, active="spotify")
    await event("navigate", page="home")
    await event("active", active="", spotifyPid=222)
    await keys("Right", "Right", "Up", "Right")
    await focus(1)
    await keys("Return")
    await expect("spotify.control", {"pid": 222, "command": "playpause"})
    toggle(False)
    await focus(0)
    await keys("Right")
    await focus(2)
    await event("active", spotifyPid=111)
    await focus(0)
    await keys("Right")
    await focus(1)
    if idle:
        # Keep the Wayland keyboard connected during the actual idle delay.
        wake = await asyncio.create_subprocess_exec(
            "wtype", "-s", "68000", "-k", "Return", "-s", "65", "-k", "Return", "-s", "150", env=env)
        try:
            await asyncio.sleep(62)
            await focus(None)
            assert await wake.wait() == 0
        finally:
            if wake.returncode is None:
                wake.terminate()
                await wake.wait()
    else:
        await event("saver")
        await focus(None)
        await keys("Return")
    await focus(1)
    # The dashboard deliberately consumes the entire 300 ms wake burst.
    await asyncio.sleep(.4)
    assert not calls.read_text(), "Wake activated the player"
    await keys("Return")
    await expect("spotify.control", {"pid": 111, "command": "playpause"})
    await keys("Left", "Return")
    await focus(None)  # Now Playing
    await event("active", spotifyPid=222)
    await focus(0)
    events.close()
    await wait_for(lambda: (root / "watches").read_text().count("ready") == 2)
    events = connect()
    await event("snapshot", preferences=prefs, spotifyPid=222, active="")
    await focus(None)
    await keys("Up")
    await focus(0)
    await event("active", spotifyPid=0)
    await focus(None)
    await keys("Return", "Return")
    await expect("app.launch", {"id": "jellyfin"})
    # Dock must keep its own selection. No player matches 333, so the
    # other two media sessions must never enable toggle or supply actions.
    await event("navigate", page="home")
    await event("snapshot", preferences=dict(prefs, homeLayout="dock"), spotifyPid=333)
    await keys("Right", "Up", "Right")
    await focus(2)
    await keys("Left")
    await focus(0)
    await keys("Return")
    await expect("app.launch", {"id": "spotify"})
    await event("active", spotifyPid=0)
    await keys("Return")
    await expect("app.launch", {"id": "youtube"})
    print("Spotify widget, player changes, saver wake, reconnect and Home focus passed")


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--idle", action="store_true", help="wait for a one-minute idle timeout instead of manual start")
args = parser.parse_args()
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    try:
        with ExitStack() as stack:
            asyncio.run(run(root, stack, args.idle))
    except Exception:
        print((root / "log").read_text()[-1600:])
        raise
