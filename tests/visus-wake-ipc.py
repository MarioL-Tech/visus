"""Private Sway and real QML IPC. No keyboard events, live Core or target."""
import argparse
import asyncio
import json
import subprocess

from visus_wayland import DASHBOARD, run


async def check(tv):
    shell = str(DASHBOARD / "shell.qml")
    env = dict(tv.env, VISUS_SHELL=shell)
    cwd = tv.calls.parent
    helper = ["bash", "-eu", str(DASHBOARD.parent / "wake-key.sh")]

    def status():
        reply = subprocess.check_output(
            ["qs", "ipc", "-p", shell, "call", "screensaver", "status"], cwd=cwd, env=env, timeout=3)
        return json.loads(reply)

    def consume():
        subprocess.run([*helper, "ok"], cwd=cwd, env=env, check=True, timeout=3)

    def clock():
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "60,60 4x4", "-"], env=env)
        return ppm[-3:] == bytes.fromhex("050608")

    prefs = dict(homeLayout="dock", animations=False, wallpaper="solid", saver=1 if args.idle else 0, timeout=0)
    await tv.event("snapshot", preferences=prefs, active="", spotifyPid=0)
    await tv.event("navigate", page="home")
    initial = status()
    assert initial == dict(saving=False, visible=False, dashboard=True, guard=False, exits=0, ipcConsumed=0)
    if args.idle:
        await asyncio.sleep(61)
    else:
        await tv.event("saver")
    await tv.wait_for(clock)
    active = dict(initial, saving=True, visible=True)
    assert status() == active
    await asyncio.sleep(.2)
    assert status() == active and clock(), "Status changed saver state"
    consume()
    await tv.wait_for(lambda: not clock())
    assert status() == dict(initial, exits=1, ipcConsumed=1, guard=True)
    consume()
    await asyncio.sleep(.65)
    assert status() == dict(initial, exits=1, ipcConsumed=2)
    assert not tv.calls.read_text(), "Core received a wake or repeat"
    consume()
    await tv.expect("handset.press", {"button": "ok"})  # stub only
    assert status() == dict(initial, exits=1, ipcConsumed=2)
    print("Read-only status, visible clock, wake, repeat suppression and stub forwarding passed")


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--idle", action="store_true", help="use a full minute of idle instead of a manual saver")
args = parser.parse_args()
run(check)
