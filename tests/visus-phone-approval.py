"""Private dashboard and pairing client. No real handset, QR secret or network."""
import asyncio
import sys

from visus_wayland import DASHBOARD, run

REPLIES = """
case "$1" in
    remote.pair)
        if [ -f delay-image ]; then
            touch encoding
            while [ -f delay-image ]; do sleep .05; done
            echo '{"check":false,"image":"data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="}'
            touch returned
            exit 0
        fi ;;
    remote.status) echo '{"origin":"https://visus.invalid","count":1,"remaining":0}'; exit 0 ;;
    remote.check)
        if [ -f returned ]; then touch rechecked; fi
        echo '{"check":true,"image":"data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="}'; exit 0 ;;
esac
"""


async def test(tv):
    tv.start("wtype", "-s", "60000")
    root = tv.calls.parent
    helper = root / "visus-phone-approval"
    helper.write_text(f"""#!{sys.executable} -B
import sys
sys.path.insert(0, {str(DASHBOARD.parent)!r})
import visus_g20s
visus_g20s.PHONE_SOCKET = "phone.sock"
visus_g20s.SOCKET = "forbidden.sock"
sys.exit(0 if visus_g20s.request("phone") else 1)
""")
    helper.chmod(0o700)
    attempts = asyncio.Queue()

    async def connected(reader, writer):
        writer.write(b"ready\n")
        await writer.drain()
        attempts.put_nowait((reader, writer))

    async with await asyncio.start_unix_server(connected, str(root / "phone.sock")):
        await asyncio.sleep(.6)
        await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0),
                       remoteEnabled=True, active="")
        await tv.event("navigate", page="settings")
        await tv.keys("Down", "Right", "Right", "Return")
        # A late QR reply must not appear when the dashboard returns.
        (root / "delay-image").touch()
        await tv.keys("F12")
        await tv.wait_for((root / "encoding").exists)
        await tv.event("active", active="mpv")
        await tv.event("active", active="")
        (root / "delay-image").unlink()
        await tv.wait_for((root / "returned").exists)
        await tv.keys("Return")
        assert (root / "rechecked").exists(), "Late image displaced the fresh connection check"
        assert attempts.empty() and not tv.calls.read_text(), "HTTPS check issued a code or armed approval"

        async def arm():
            await tv.keys("Return")
            return await asyncio.wait_for(attempts.get(), 3)

        async def reply(writer, value):
            writer.write(value)
            await writer.drain()
            writer.close()
            await writer.wait_closed()
            await asyncio.sleep(.4)

        reader, writer = await arm()
        await tv.keys("Return", "Return", "Return")
        assert attempts.empty() and not tv.calls.read_text()
        await reply(writer, b"spotify\n")
        assert not tv.calls.read_text(), "Chrome reply authorized pairing"

        for cancel in ("Down", "Escape"):
            reader, writer = await arm()
            await tv.keys(cancel)
            assert await asyncio.wait_for(reader.read(), 3) == b""
            writer.close()
            assert not tv.calls.read_text(), "Cancelled hold issued a code"
            await tv.keys("Up" if cancel == "Down" else "Return")

        # A new Core watch cannot inherit the prior receiver approval.
        reader, writer = await arm()
        await tv.reconnect()
        assert await asyncio.wait_for(reader.read(), 2) == b""
        writer.close()
        await tv.keys("F12")
        assert not tv.calls.read_text(), "Pairing continued without a Core snapshot"
        await tv.event("snapshot", remoteEnabled=True, active="")
        await tv.keys("Return")  # Check the connection again after reconnect.
        assert attempts.empty() and not tv.calls.read_text()
        reader, writer = await arm()
        await reply(writer, b"phone\n")
        await tv.expect("remote.pair", {})
        assert attempts.empty()
        # The command stub deliberately leaves the check QR on screen.
        await tv.keys("F12")
        await tv.expect("remote.pair", {})
        await tv.keys("Escape", "Escape")
        await tv.expect("remote.cancel", {})
        await tv.event("navigate", page="settings")
        await tv.keys("Down", "Right", "Right", "Return")
        await tv.keys("Return")
        reader, writer = await arm()
        await tv.keys("Home")
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()
        await tv.expect("remote.cancel", {})
        print("Phone check, repeated OK, wrong reply, cancellation, pairing approval and F12 passed")


run(test, REPLIES)
