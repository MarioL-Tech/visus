"""TV-only pairing removal using disposable device IDs and a fake hold socket."""
import asyncio
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run

REPLIES = """
case "$1" in
    remote.status) touch roster-loaded
        echo '{"origin":"https://visus.invalid","count":2,"remaining":0,
        "devices":[{"id":"0001-1111-2222","paired":"2026-01-01 12:00"},
                   {"id":"0002-3333-4444","paired":"2026-01-01 12:00"}]}'; exit 0 ;;
esac
"""


async def check(tv, *, replay=False):
    tv.start("wtype", "-s", "90000")
    root = tv.calls.parent
    helper = root / "visus-revoke-approval"
    assert shutil.which(helper.name, path=tv.env["PATH"]) is None
    helper.write_text(f"""#!{sys.executable} -B
import sys
sys.path.insert(0, {str(DASHBOARD.parent)!r})
import visus_g20s
visus_g20s.REVOKE_SOCKET = "revoke.sock"
visus_g20s.SOCKET = visus_g20s.SHARE_SOCKET = visus_g20s.PHONE_SOCKET = "forbidden.sock"
sys.exit(0 if visus_g20s.request("revoke") else 1)
""")
    helper.chmod(0o700)
    attempts = asyncio.Queue()
    connections = 0
    delay_ready = False
    commands = []

    def totals(expected):
        assert connections == expected and attempts.empty() and not tv.calls.read_text()
        log = (root / "log").read_text(errors="replace")
        assert not any(word in log for word in ("TypeError", "ReferenceError", "Binding loop",
                                               "Invalid Core event", "stale removal callback"))
        print("Replay" if replay else "Unmodified dashboard",
              "connections:", connections, "inert commands:", commands, flush=True)
        return log

    async def expect(action, data):
        await tv.expect(action, data)
        commands.append((action, data))

    async def connected(reader, writer):
        nonlocal connections
        connections += 1
        if not delay_ready:
            writer.write(b"ready\n")
            await writer.drain()
        attempts.put_nowait((reader, writer))

    async def arm():
        await tv.keys("Return")
        return await asyncio.wait_for(attempts.get(), 3)

    async def reply(writer, value):
        writer.write(value)
        await writer.drain()
        writer.close()
        await writer.wait_closed()
        await asyncio.sleep(.4)

    mint = bytes.fromhex("83f7d1")

    def crop(area):
        return subprocess.check_output(["grim", "-t", "ppm", "-g", area, "-"], env=tv.env)

    def device_id():
        # Only the ID uses the accent here. Exclude the clock, guidance
        # and the edge of the focused panel behind DeviceAccess.
        return crop("145,380 620x70").split(b"\n", 3)[3]

    def guidance():
        return crop("140,535 1640x320")

    def paired_row():
        return crop("140,479 700x12").count(mint) > 400

    async with await asyncio.start_unix_server(connected, str(root / "revoke.sock")):
        await asyncio.sleep(.6)
        await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0, timeout=0),
                       remoteEnabled=True, active="")
        await tv.event("navigate", page="settings")
        # Check each highlighted tile before OK. The watch pipe opens
        # before the Settings grid has necessarily appeared.
        await tv.wait_for(lambda: crop("140,345 400x24").count(mint) > 600)
        for key, x in (("Down", 140), ("Right", 727), ("Right", 1314)):
            await tv.keys(key)
            await tv.wait_for(lambda: crop(f"{x},545 400x24").count(mint) > 600)
        await tv.keys("Return")
        await tv.wait_for((root / "roster-loaded").exists)
        await tv.wait_for(lambda: crop("140,343 700x12").count(mint) > 400)
        await tv.keys("Down")
        await tv.wait_for(paired_row)
        await tv.keys("Return")
        await tv.wait_for(lambda: device_id().count(mint) > 3000)
        first = device_id()
        initial = guidance()

        # Reopening the same fictional ID changed 1,365 lettering pixels;
        # the other ID differed by over 9,000. Use this only for readiness.
        # The command recorder still requires the exact ID.
        def id_difference():
            frame = device_id()
            if frame.count(mint) <= 3000:
                return None
            return sum(frame[i:i+3] != first[i:i+3] for i in range(0, len(first), 3))

        def first_id():
            changed = id_difference()
            return changed is not None and changed < 3000

        def second_id():
            changed = id_difference()
            return changed is not None and changed > 6000

        async def reopen():
            await tv.wait_for(paired_row)
            await tv.keys("Return")
            await tv.wait_for(first_id)

        assert attempts.empty() and not tv.calls.read_text()

        # A missing executable can emit neither started nor exited.
        # Restore it first on the same row, then after a move to row two.
        missing = root / "uninstalled"
        for move in (False, True):
            await tv.wait_for(first_id)
            helper.rename(missing)
            await tv.keys("Return")
            await tv.wait_for(lambda: guidance() != initial)
            waiting = guidance()
            if move:
                await tv.keys("Right")
                await tv.wait_for(second_id)
            else:
                await asyncio.sleep(1)
                await tv.wait_for(lambda: guidance() != waiting)
                assert first_id() and guidance() != initial, "Expected retry guidance on the same row"
            missing.rename(helper)
            await asyncio.sleep(.35)
            assert attempts.empty() and not tv.calls.read_text()
            delay_ready = move and not replay
            reader, writer = await arm()
            assert not tv.calls.read_text()
            if not move:
                await tv.keys("Escape")
                assert await asyncio.wait_for(reader.read(), 3) == b""
                writer.close()

        assert connections == 2 and not tv.calls.read_text()
        if delay_ready:
            # The start timer must not shorten the receiver's own wait.
            await asyncio.sleep(5.3)
            await tv.keys("Return")
            assert connections == 2 and not tv.calls.read_text()
            writer.write(b"ready\n")
            await writer.drain()
            delay_ready = False
        await asyncio.sleep(.35)
        assert not tv.calls.read_text()
        await reply(writer, b"revoke\n")
        await expect("remote.revokeOne", {"id": "0002-3333-4444"})
        await reopen()
        assert attempts.empty() and not tv.calls.read_text()

        # A first F12 retires the running hold but cannot remove the row.
        reader, writer = await arm()
        await tv.keys("F12", "Return")
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()
        assert connections == 3 and not tv.calls.read_text()
        await tv.keys("F12")
        await expect("remote.revokeOne", {"id": "0001-1111-2222"})
        if replay:
            await asyncio.sleep(.35)
            log = totals(3)
            for event in ("notice 0001 0001", "start 0001 0001", "start 0001 0002", "F12 0001 0001"):
                assert log.count("removal replay " + event) == 1, event
            return
        await reopen()

        reader, writer = await arm()
        await tv.event("active", active="mpv")
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()
        await tv.event("active", active="")
        assert not tv.calls.read_text(), "Hidden prompt removed a device"
        await asyncio.sleep(.6)
        reader, writer = await arm()
        await tv.reconnect()
        assert await asyncio.wait_for(reader.read(), 2) == b""
        writer.close()
        await tv.event("snapshot", remoteEnabled=True, active="")
        assert not tv.calls.read_text(), "Disconnected removal was replayed"
        await tv.keys("Return", "Right")  # Reopen the fresh roster, select the second entry.
        for wrong in (b"phone\n", b"share\n", b"spotify\n"):
            _, writer = await arm()
            await tv.keys("Return", "Return")
            assert attempts.empty()
            await reply(writer, wrong)
            assert not tv.calls.read_text(), "Another purpose revoked a browser"

        for cancel in ("Right", "Escape"):
            reader, writer = await arm()
            await tv.keys(cancel)
            assert await asyncio.wait_for(reader.read(), 3) == b""
            writer.close()
            assert not tv.calls.read_text()

        # Still on the second ID after cancelling a hold.
        _, writer = await arm()
        await reply(writer, b"revoke\n")
        await expect("remote.revokeOne", {"id": "0002-3333-4444"})

        # The command stub records actions but does not mutate the list.
        await tv.keys("Return", "F12", "Right", "F12")
        assert not tv.calls.read_text(), "F12 confirmation followed a different selection"
        await tv.keys("Escape", "Left", "F12", "F12")
        await expect("remote.revokeOne", {"id": "0001-1111-2222"})
        await tv.keys("Down", "Return", "Return")
        assert attempts.empty() and not tv.calls.read_text(), "OK reached revoke-all"

        # A watch snapshot or active="" doesn't mean the selected row
        # has rendered again. Compare just the focused panel, not the clock.
        def row():
            return crop("80,610 840x135")

        await tv.wait_for(lambda: row().count(mint) > 200)
        idle = row()
        await tv.keys("F12")
        armed = row()
        assert armed != idle and armed.count(mint) > 200
        await tv.reconnect()
        await tv.event("snapshot", remoteEnabled=True, active="")
        await tv.wait_for(lambda: row() == idle)
        await tv.keys("F12")
        assert not tv.calls.read_text(), "Revoke-all stayed armed across a new Core watch"
        assert row() == armed
        await tv.keys("Escape")
        assert row() == idle
        await tv.keys("F12")
        assert row() == armed
        await tv.event("active", active="mpv")
        await tv.wait_for(lambda: row().count(mint) < 200)
        await tv.event("active", active="")
        await tv.wait_for(lambda: row() == idle)
        await tv.keys("F12")
        assert not tv.calls.read_text(), "Revoke-all confirmation survived loss of TV focus"
        assert row() == armed
        await tv.keys("F12")
        await expect("remote.revoke", {})
        await tv.keys("Up", "Return")
        reader, writer = await arm()
        await tv.keys("Home")
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()
        await expect("remote.cancel", {})
        await asyncio.sleep(.35)
        totals(12)
        print("Single pairing selection, wrong-purpose holds, cancellation, F12 and revoke-all isolation passed")


run(check, REPLIES)

# Only the second pass retains retired clients. Inject their late signals
# during a failure notice, both fresh starts, and keyboard confirmation.
require_private()
with TemporaryDirectory() as directory:
    root = Path(directory)
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DASHBOARD / name, root / name)
    panel = root / "DeviceAccess.qml"
    source = panel.read_text().replace("id: access", """id: access
    property var old: null
    onNoticeChanged: if (notice.startsWith("No approval.")) replay("notice")
    onKeyboardTargetChanged: if (keyboardTarget) replay("F12")
    function replay(stage) {
        if (!old) return
        const client = hold, before = notice, keyboard = keyboardTarget, row = target
        const launched = old.launched, ready = old.ready
        old.startup.triggered()
        old.started()
        old.stdout.read("ready")
        if (old.launched !== launched || old.ready !== ready)
            throw Error("stale removal callback changed the retired client")
        old.ready = true
        old.exited(0, 0)
        old.ready = ready
        if (client !== hold || notice !== before || keyboardTarget !== keyboard || row !== target ||
                (client && (client.ready || !client.current())))
            throw Error("stale removal callback changed the current review")
        console.log("removal replay", stage, old.targetId.slice(0,4), target.slice(0,4))
        if (stage !== "notice") old = null
    }""")
    source = source.replace("client.destroy()", "old = client")
    source = source.replace("launched = true", 'launched = true; access.replay("start")')
    panel.write_text(source)
    with patch("visus_wayland.DASHBOARD", root):
        run(lambda tv: check(tv, replay=True), REPLIES)
