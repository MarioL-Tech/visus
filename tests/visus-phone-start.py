"""Phone prompt startup only. No pairing material, receiver or approval socket."""
import asyncio
import fcntl
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run


# A static one-pixel placeholder, never a scannable code. Pair is only
# a command marker; returning an error keeps the same check on screen.
REPLIES = """
case "$1" in
    remote.status)
        if [ -f second ]; then
            echo '{"origin":"Fixture B","count":0,"remaining":0}'
        else
            echo '{"origin":"Fixture A","count":0,"remaining":0}'
        fi; exit 0 ;;
    remote.check)
        echo "$1 $2" >> calls
        echo '{"check":true,"image":"data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="}'
        exit 0 ;;
    remote.pair)
        echo "$1 $2" >> calls
        echo '{"error":"Fixture marker only"}'; exit 0 ;;
esac
"""


async def check(tv, *, replay=False):
    tv.start("wtype", "-s", "90000")
    root = tv.calls.parent
    helper = root / "visus-phone-approval"
    assert shutil.which(helper.name, path=tv.env["PATH"]) is None
    absent = root / "uninstalled"
    absent.write_text(f"""#!{sys.executable} -IB
import fcntl, sys, time
from pathlib import Path
assert len(sys.argv) == 1
with open("active", "a") as active:
    fcntl.flock(active, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with open("starts", "a") as out:
        print("start", file=out)
    n = str(len(Path("starts").read_text().splitlines()))
    limit = time.monotonic() + 18
    while time.monotonic() < limit:
        if Path("ready" + n).exists():
            print("ready", flush=True)
            Path("ready" + n).unlink()
        done = Path("finish" + n)
        if done.exists():
            sys.exit(int(done.read_text()))
        time.sleep(.025)
    sys.exit(9)
""")
    absent.chmod(0o700)
    attempts = 0
    commands = []

    def starts():
        path = root / "starts"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def idle():
        # A cancelled fake process must actually relinquish its file.
        with (root / "active").open("a") as active:
            try:
                fcntl.flock(active, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            return True

    def quiet():
        assert starts() == attempts and not tv.calls.read_text(), (starts(), attempts, commands)

    def totals(expected):
        quiet()
        assert attempts == expected and idle()
        log = (root / "log").read_text(errors="replace")
        assert not any(word in log for word in ("TypeError", "ReferenceError", "Binding loop",
                                               "Invalid Core event", "stale phone callback"))
        print("Replay" if replay else "Unmodified dashboard", "stub starts:", starts(),
              "inert commands:", commands, flush=True)
        return log

    async def expect(action):
        await tv.expect("remote." + action, {})
        commands.append(action)
        await asyncio.sleep(.25)
        quiet()

    def crop(area):
        return subprocess.check_output(["grim", "-t", "ppm", "-g", area, "-"], env=tv.env)

    def footer():
        return crop("85,920 1750x100")

    async def begin():
        quiet()
        await tv.keys("Return")
        await expect("check")
        await tv.wait_for(lambda: footer().count(bytes.fromhex("a3ddff")) > 200)

    async def arm(stage):
        nonlocal attempts
        quiet()
        await tv.keys("Return")
        attempts += 1
        await asyncio.sleep(.4)
        assert starts() == attempts and not idle(), (stage, starts(), commands)
        quiet()

    async def ready():
        before = footer()
        (root / f"ready{attempts}").touch()
        await tv.wait_for(lambda: footer() != before)
        quiet()

    async def finish(code):
        (root / f"finish{attempts}").write_text(str(code))
        await tv.wait_for(idle)
        await asyncio.sleep(.35)

    async def cancelled():
        await tv.wait_for(idle)
        await asyncio.sleep(.25)
        quiet()

    mint = bytes.fromhex("83f7d1")
    await asyncio.sleep(.6)
    await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0, timeout=0),
                   remoteEnabled=True, active="")
    await tv.event("navigate", page="settings")
    await tv.wait_for(lambda: crop("140,345 400x24").count(mint) > 600)
    for key, x in (("Down", 140), ("Right", 727), ("Right", 1314)):
        await tv.keys(key)
        await tv.wait_for(lambda: crop(f"{x},545 400x24").count(mint) > 600)
    await tv.keys("Return")
    await tv.wait_for(lambda: crop("140,343 700x12").count(mint) > 400)

    # Failed launch, Back, identical replacement image, fresh OK.
    await begin()
    initial = footer()
    await tv.keys("Return")
    await tv.wait_for(lambda: footer() != initial)
    await tv.keys("Escape")
    await begin()
    absent.rename(helper)
    await arm("restored after Back")
    if not replay:
        # Started is distinct from ready. Never time out the receiver's wait.
        await asyncio.sleep(5.3)
        await tv.keys("Return")
        assert not idle()
        quiet()
    await ready()
    await finish(0)
    await expect("pair")

    # Failed launch without leaving the check. No extra check or automatic
    # retry, even after the executable is restored. F12 retires the retry.
    helper.rename(absent)
    await tv.keys("Return")
    waiting = footer()
    await asyncio.sleep(5.3)
    assert footer() != waiting and footer().count(bytes.fromhex("a3ddff")) > 200
    absent.rename(helper)
    await asyncio.sleep(.4)
    await arm("retry on the original check")
    await ready()
    await tv.keys("F12")
    await expect("pair")
    await cancelled()

    if replay:
        # Replace only the review identity, not its pixels or origin.
        await arm("same-looking replacement")
        await tv.keys("F6")
        await cancelled()
        await arm("changed origin")
        await tv.keys("F7")
        await cancelled()
        # Even restoring the origin cannot bring back the check.
        await begin()
        await arm("fresh check after origin change")
        await ready()
        await finish(0)
        await expect("pair")
        log = totals(5)
        for stage in ("start-new", "notice", "start-same", "keyboard", "replacement", "origin"):
            assert "phone replay " + stage in log, stage
        return

    await arm("no readiness")
    await finish(0)
    quiet()
    await arm("denied")
    await ready()
    await finish(1)
    quiet()
    await arm("selection")
    await ready()
    await tv.keys("Down", "Up")
    await cancelled()
    await arm("Back")
    await tv.keys("Escape")
    await cancelled()
    await begin()
    await arm("covered")
    await tv.event("active", active="mpv")
    await cancelled()
    await tv.event("active", active="")
    await asyncio.sleep(.5)
    await begin()
    await arm("watch loss")
    await ready()
    await tv.reconnect()
    await cancelled()
    await tv.keys("Return", "F12")
    quiet()
    (root / "second").touch()
    await tv.event("snapshot", remoteEnabled=True, active="")
    await tv.wait_for(lambda: crop("140,343 700x12").count(mint) > 400)
    await begin()
    await arm("Home")
    await tv.keys("Home")
    await expect("cancel")
    await cancelled()
    totals(9)


run(check, REPLIES)

# Retain retired objects only in a separate disposable dashboard.
require_private()
with TemporaryDirectory() as directory:
    root = Path(directory)
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DASHBOARD / name, root / name)
    panel = root / "Remote.qml"
    source = panel.read_text().replace("id: view\n", """id: view
    property var old: null
    onRetryChanged: if (retry) replay("notice")
    function replay(stage) {
        if (!old) return
        const current = approval, before = notice, hint = retry, review = connectionCheck
        const launched = old.launched, ready = old.ready
        old.launched = false
        old.startup.triggered()
        old.started()
        if (old.launched) throw Error("stale phone callback accepted start")
        old.launched = true
        old.ready = false
        old.stdout.read("ready")
        if (old.ready) throw Error("stale phone callback accepted readiness")
        old.ready = true
        old.exited(0, 0)
        old.exited(1, 0)
        old.launched = launched
        old.ready = ready
        if (current !== approval || before !== notice || hint !== retry || review !== connectionCheck ||
                (current && (!current.current() || current.ready)))
            throw Error("stale phone callback affected current review")
        console.log("phone replay", stage)
        if (stage !== "notice") old = null
    }
""")
    source = source.replace("attempt.destroy()", "old = attempt")
    source = source.replace("attempt.startup.start()", """
                if (old) replay(old.review === connectionCheck ? "start-same" : "start-new")
                attempt.startup.start()""")
    source = source.replace('confirm = false\n            request("pair")',
                            'confirm = false; replay("keyboard")\n            request("pair")')
    source = source.replace("if (event.key === Qt.Key_Home)", """if (event.key === Qt.Key_F6) {
            connectionCheck = {origin: currentOrigin}
            replay("replacement")
            return
        }
        if (event.key === Qt.Key_F7) {
            const previous = view.status
            view.status = Object.assign({}, previous, {origin: "Changed"})
            view.status = previous
            if (checking || qr || approval) throw Error("stale phone callback revived check")
            replay("origin")
            return
        }
        if (event.key === Qt.Key_Home)""")
    panel.write_text(source)
    with patch("visus_wayland.DASHBOARD", root):
        run(lambda tv: check(tv, replay=True), REPLIES)
