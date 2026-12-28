"""Settings sign-in review only: private seat, fake helpers, no browser or account."""
import asyncio
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run


# Record requests but return no status. A marker is not a receipt.
REPLIES = """
if [ "$1" = app.status ]; then
    echo '{"active":"","server":"","apps":[
        {"id":"spotify","installed":true,"name":"Spotify"},
        {"id":"prime","installed":true,"name":"Prime Video"},
        {"id":"disney","installed":true,"name":"Disney+"},
        {"id":"joyn","installed":true,"name":"Joyn"}]}'
    exit 0
fi
echo "$1 $2" >> calls
exit 1
"""


async def check(tv, *, replay=False):
    tv.start("wtype", "-s", "90000")
    root = tv.calls.parent
    helper = root / "visus-spotify-approval"
    assert shutil.which(helper.name, path=tv.env["PATH"]) is None
    absent = root / "uninstalled"
    absent.write_text(f"""#!{sys.executable} -IB
import socket, sys
assert len(sys.argv) == 1
with socket.socket(socket.AF_UNIX) as link:
    link.settimeout(20)
    link.connect("trial.sock")
    with link.makefile("rb") as stream:
        line = stream.readline()
        if line == b"ready\\n":
            print("ready", flush=True)
            line = stream.readline()
        sys.exit(0 if line == b"success\\n" else 1)
""")
    absent.chmod(0o700)
    attempts = asyncio.Queue()
    connections = 0
    commands = []

    async def connected(reader, writer):
        nonlocal connections
        connections += 1
        attempts.put_nowait((reader, writer))

    def quiet():
        assert attempts.empty() and not tv.calls.read_text(), (connections, commands)

    def totals(expected):
        quiet()
        assert connections == expected, connections
        log = (root / "log").read_text(errors="replace")
        assert not any(word in log for word in ("TypeError", "ReferenceError", "Binding loop",
                                               "Invalid Core event", "stale sign-in callback"))
        print("Replay" if replay else "Unmodified dashboard",
              "fake helper connections:", connections, "inert commands:", commands, flush=True)
        return log

    async def arm(stage):
        quiet()
        await tv.keys("Return")
        try:
            pair = await asyncio.wait_for(attempts.get(), 3)
        except TimeoutError:
            raise AssertionError((stage, connections, commands)) from None
        quiet()
        return pair

    async def send(pair, line):
        reader, writer = pair
        writer.write(line + b"\n")
        await writer.drain()
        await asyncio.sleep(.35)

    async def closed(pair):
        reader, writer = pair
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()
        await writer.wait_closed()

    async def expect(app):
        name, data = ("app.spotifySignIn", {}) if app == "spotify" else ("app.chromeSignIn", {"id": app})
        await tv.expect(name, data)
        commands.append((name, data))
        await asyncio.sleep(.35)
        quiet()

    async def approve(pair, app):
        await send(pair, b"ready")
        quiet()
        await send(pair, b"success")
        await closed(pair)
        await expect(app)

    mint = bytes.fromhex("83f7d1")

    def crop(area):
        return subprocess.check_output(["grim", "-t", "ppm", "-g", area, "-"], env=tv.env)

    def footer():
        return crop("85,930 1750x70")

    async def open_panel(protected):
        await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0, timeout=0),
                       remoteEnabled=protected, active="")
        await tv.event("navigate", page="settings")
        await tv.wait_for(lambda: crop("140,345 400x24").count(mint) > 600)
        for key, x in (("Down", 140), ("Right", 727)):
            await tv.keys(key)
            await tv.wait_for(lambda: crop(f"{x},545 400x24").count(mint) > 600)
        await tv.keys("Return")
        await tv.wait_for(lambda: crop("110,203 1650x8").count(mint) > 1000)

    async def choose(row):
        await tv.wait_for(lambda: crop(f"110,{203 + row * 123} 1650x8").count(mint) > 1000)
        await tv.keys("Return", "Right")
        # Sign in is the second of three actions for Spotify, two elsewhere.
        x = 760 if row == 1 else 1040
        await tv.wait_for(lambda: crop(f"{x},545 350x12").count(mint) > 500)

    async with await asyncio.start_unix_server(connected, str(root / "trial.sock")):
        await asyncio.sleep(.6)
        await open_panel(True)
        await tv.keys("Down")
        await choose(1)
        initial = footer()
        await tv.keys("Return")
        await tv.wait_for(lambda: footer() != initial)
        await tv.keys("Escape", "Down")
        await choose(2)
        absent.rename(helper)
        pair = await arm("fresh Prime OK after missing Spotify helper")
        if not replay:
            # The helper started. Only its fake readiness reply is delayed.
            await asyncio.sleep(5.3)
            await tv.keys("Return")
            quiet()
        await approve(pair, "prime")

        # Stay on Prime through a failed start. Reinstalling the helper
        # must not relaunch it, and only a fresh OK may start another try.
        helper.rename(absent)
        await tv.keys("Return")
        waiting = footer()
        await asyncio.sleep(5.3)
        assert footer() != waiting and footer().count(mint) > 200, "Missing retry guidance"
        absent.rename(helper)
        await asyncio.sleep(.35)
        await approve(await arm("same Prime ID after timeout"), "prime")

        pair = await arm("independent keyboard approval")
        await send(pair, b"ready")
        quiet()
        await tv.keys("F12")
        await closed(pair)
        await expect("prime")
        if replay:
            pair = await arm("policy change")
            await send(pair, b"ready")
            await closed(pair)
            log = totals(4)
            for entry in ("start spotify prime", "notice prime prime", "start prime prime",
                          "keyboard prime prime", "policy prime prime"):
                assert "sign-in replay " + entry in log, entry
            return

        await tv.keys("Escape", "Down")
        await choose(3)
        pair = await arm("denied")
        await send(pair, b"ready")
        await send(pair, b"denied")
        await closed(pair)
        await approve(await arm("Disney"), "disney")
        await tv.keys("Escape", "Down")
        await choose(4)
        await approve(await arm("Joyn"), "joyn")
        await tv.keys("Escape", "Up", "Up", "Up")
        await choose(1)
        pair = await arm("missing ready")
        await send(pair, b"success")
        await closed(pair)
        pair = await arm("selection")
        await tv.keys("Left", "Right")
        await closed(pair)
        pair = await arm("focus")
        await tv.event("active", active="mpv")
        await closed(pair)
        await tv.event("active", active="")
        await asyncio.sleep(.5)
        pair = await arm("watch")
        await tv.reconnect()
        await closed(pair)
        await tv.keys("Return", "F12")
        await tv.event("snapshot", remoteEnabled=True, active="")
        await approve(await arm("Spotify"), "spotify")
        pair = await arm("Home")
        await tv.keys("Home")
        await closed(pair)
        quiet()

        await open_panel(False)
        await tv.keys("Down")
        await choose(1)
        await tv.keys("Return")
        await expect("spotify")
        # A stricter policy reaches an already open panel.
        await tv.event("snapshot", remoteEnabled=True, active="")
        pair = await arm("new protection")
        await send(pair, b"ready")
        await tv.keys("Escape")
        await closed(pair)
        totals(13)


run(check, REPLIES)

# Only this second, disposable copy retains old clients and injects signals.
require_private()
with TemporaryDirectory() as directory:
    root = Path(directory)
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DASHBOARD / name, root / name)
    panel = root / "AppSettings.qml"
    source = panel.read_text().replace("id: view\n", """id: view
    property var old: null
    property bool testPolicy: false
    onNoticeChanged: if (notice.startsWith("No remote confirmation.")) replay("notice")
    function replay(stage) {
        if (!old) return
        const current = approval, before = notice, app = signInTarget
        const ready = old.ready, launched = old.launched
        old.startup.triggered()
        old.started()
        old.stdout.read("ready")
        if (old.ready !== ready || old.launched !== launched)
            throw Error("stale sign-in callback updated retired client")
        old.ready = true
        old.exited(0, 0)
        old.ready = ready
        if (approval !== current || notice !== before || signInTarget !== app ||
                (current && (!current.current() || current.ready)))
            throw Error("stale sign-in callback changed review")
        console.log("sign-in replay", stage, old.appId, app)
        if (stage !== "notice") old = null
    }
""")
    source = source.replace("client.destroy()", "old = client")
    source = source.replace("client.startup.start()", 'replay("start"); client.startup.start()')
    source = source.replace("if (localKey) stopApproval()", """if (localKey) {
            stopApproval()
            replay("keyboard")
            testPolicy = true
        }""")
    source = source.replace("check.ready = true", """if (view.testPolicy) {
                        view.localKeyRequired = false
                        view.localKeyRequired = true
                        view.replay("policy")
                        return
                    }
                    check.ready = true""")
    panel.write_text(source)
    with patch("visus_wayland.DASHBOARD", root):
        run(lambda tv: check(tv, replay=True), REPLIES)
