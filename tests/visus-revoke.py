"""TV-only pairing removal using disposable device IDs and a fake hold socket."""
import asyncio
import sys

from visus_wayland import DASHBOARD, run

REPLIES = """
case "$1" in
    remote.status) echo '{"origin":"https://visus.invalid","count":2,"remaining":0,
        "devices":[{"id":"0001-1111-2222","paired":"2026-01-01 12:00"},
                   {"id":"0002-3333-4444","paired":"2026-01-01 12:00"}]}'; exit 0 ;;
esac
"""


async def check(tv):
    tv.start("wtype", "-s", "60000")
    root = tv.calls.parent
    helper = root / "visus-revoke-approval"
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

    async def connected(reader, writer):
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

    async with await asyncio.start_unix_server(connected, str(root / "revoke.sock")):
        await asyncio.sleep(.6)
        await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0),
                       remoteEnabled=True, active="")
        await tv.event("navigate", page="settings")
        await tv.keys("Down", "Right", "Right", "Return")
        await tv.keys("Down", "Return")
        assert attempts.empty() and not tv.calls.read_text()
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
        await tv.expect("remote.revokeOne", {"id": "0002-3333-4444"})

        # The command stub records actions but does not mutate the list.
        await tv.keys("Return", "F12", "Right", "F12")
        assert not tv.calls.read_text(), "F12 confirmation followed a different selection"
        await tv.keys("Escape", "Left", "F12", "F12")
        await tv.expect("remote.revokeOne", {"id": "0001-1111-2222"})
        await tv.keys("Down", "Return", "Return")
        assert attempts.empty() and not tv.calls.read_text(), "OK reached revoke-all"
        await tv.keys("F12")
        await tv.reconnect()
        await tv.event("snapshot", remoteEnabled=True, active="")
        await tv.keys("F12")
        assert not tv.calls.read_text(), "Revoke-all stayed armed across a new Core watch"
        await tv.keys("Escape")
        await tv.keys("F12")
        await tv.event("active", active="mpv")
        await tv.event("active", active="")
        await tv.keys("F12")
        assert not tv.calls.read_text(), "Revoke-all confirmation survived loss of TV focus"
        await tv.keys("F12")
        await tv.expect("remote.revoke", {})
        await tv.keys("Up", "Return")
        reader, writer = await arm()
        await tv.keys("Home")
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()
        await tv.expect("remote.cancel", {})
        print("Single pairing selection, wrong-purpose holds, cancellation, F12 and revoke-all isolation passed")


run(check, REPLIES)
