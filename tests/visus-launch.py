"""Quick launch feedback on a private display. All processes below are inert stubs."""
import asyncio
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run, wait_for_dock


REPLIES = r"""
read mode < next
echo "$1 $2" >> calls
if [ "$mode" = delay ]; then read mode < gate; fi
# Even the exact message on stdout must not make an old exit 1 specific.
echo '{"error": "App not installed. Check Settings \u2192 Applications."}'
if [ "$mode" = crash ]; then kill -TERM $$; fi
exit "$mode"
"""


async def check(tv):
    root = tv.calls.parent
    log = root / "log"
    tv.start("wtype", "-s", "60000")
    os.mkfifo(root / "gate")
    gate = os.open(root / "gate", os.O_RDWR | os.O_NONBLOCK)
    tv.stack.callback(os.close, gate)
    await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=False,
                   wallpaper="solid", textSize=100, saver=0, timeout=0), active="", spotifyPid=0)
    await wait_for_dock(tv)

    def trace():
        return log.read_text(errors="replace")

    async def completed(before):
        await tv.wait_for(lambda: trace().count("fixture-exit") == before + 1)
        await asyncio.sleep(.1)

    async def press(mode, home=False):
        before = trace().count("fixture-exit")
        (root / "next").write_text(mode + "\n")
        await tv.keys("Home" if home else "Return")
        await tv.expect("app.home" if home else "app.launch", {} if home else {"id": "jellyfin"})
        if mode != "delay":
            await completed(before)

    async def release():
        before = trace().count("fixture-exit")
        os.write(gate, b"42\n")
        await completed(before)

    def painted(x, width):
        frame = subprocess.check_output(["grim", "-t", "ppm", "-g", f"{x},625 {width}x44", "-"], env=tv.env)
        return frame.count(bytes.fromhex("c2eaff")) > 50

    await press("42")
    await tv.wait_for(lambda: painted(520, 400))
    assert trace().count("fixture-missing") == 1
    for mode in ("1", "127", "crash"):
        await press(mode)
        await tv.wait_for(lambda: painted(94, 300) and not painted(520, 400))
        await tv.event("navigate", page="home")
    await press("42", home=True)
    await tv.wait_for(lambda: painted(94, 300) and not painted(520, 400))
    await tv.event("navigate", page="home")

    # A fresh launch of the same ID, Home, and a watch navigation each
    # retire the previous notification, not the command itself.
    for replacement in ("launch", "home", "navigate"):
        await press("delay")
        if replacement == "navigate":
            await tv.event("navigate", page="home")
        else:
            await press("0", home=replacement == "home")
        await release()
        assert trace().count("fixture-missing") == 1
        assert not painted(94, 300)
    await press("42")
    await tv.wait_for(lambda: painted(520, 400))
    assert trace().count("fixture-missing") == 2 and not tv.calls.read_text()
    assert not any(word in trace() for word in ("TypeError", "ReferenceError", "Binding loop"))
    print("Quick launch: typed absence, generic failure, same-ID and Home supersession passed")


require_private()
with TemporaryDirectory() as directory:
    root = Path(directory)
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes((DASHBOARD / name).read_bytes())
    # Log only an exit marker and whether the fixed caption was ever set.
    shell = root / "shell.qml"
    text = shell.read_text().replace("if (root.launchRequest !== invocation)",
                                    'console.log("fixture-exit"); if (root.launchRequest !== invocation)')
    shell.write_text(text.replace("onMessageChanged: toast.restart()", """onMessageChanged: {
        if (message === "App not installed. Check Settings → Applications.") console.log("fixture-missing")
        toast.restart()
    }"""))
    with patch("visus_wayland.DASHBOARD", root):
        run(check, replies=REPLIES)
