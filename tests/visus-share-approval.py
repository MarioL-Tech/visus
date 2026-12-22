"""Photo and video approvals on a private Wayland seat and fake receiver socket."""
import asyncio
import sys

from visus_wayland import DASHBOARD, run


async def test(tv):
    tv.start("wtype", "-s", "60000")
    root = tv.calls.parent
    helper = root / "visus-share-approval"
    helper.write_text(f"""#!{sys.executable} -B
import sys
sys.path.insert(0, {str(DASHBOARD.parent)!r})
import visus_g20s
visus_g20s.SHARE_SOCKET = "share.sock"
visus_g20s.PHONE_SOCKET = visus_g20s.SOCKET = "forbidden.sock"
sys.exit(0 if visus_g20s.request("share") else 1)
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

    async def disconnected(reader, writer):
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()

    async def reply(writer, value):
        writer.write(value)
        await writer.drain()
        writer.close()
        await writer.wait_closed()
        await asyncio.sleep(.35)

    async def offer(identifier, video=False):
        data = dict(video=True, bytes=123456) if video else dict(width=1920, height=1080)
        await tv.event("photo", photo=dict(id=identifier, phase="offered", sender="2001:db8::1", **data))

    async with await asyncio.start_unix_server(connected, str(root / "share.sock")):
        await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid",
                       saver=0, textSize=100), remoteEnabled=True, active="")
        await tv.event("photo", photo=dict(id="waiting", phase="waiting"))
        await tv.keys("Return", "F12")
        await offer("first")
        assert attempts.empty() and not tv.calls.read_text()
        for wrong in (b"phone\n", b"spotify\n", b""):
            _, writer = await arm()
            await tv.keys("Return", "Return")
            assert attempts.empty() and not tv.calls.read_text()
            await reply(writer, wrong)
            assert not tv.calls.read_text(), "Unrelated or failed check approved an offer"

        old = await arm()
        await offer("replacement", video=True)
        await disconnected(*old)
        assert not tv.calls.read_text()
        for key in ("Escape", "Home"):
            await offer("decline")
            old = await arm()
            await tv.keys(key)
            await disconnected(*old)
            await tv.expect("photo.close", {"id": "decline"})
            await tv.event("photo", photo=None)

        await offer("obscured")
        old = await arm()
        await tv.event("active", active="mpv")
        await disconnected(*old)
        assert not tv.calls.read_text()
        await tv.event("active", active="")
        await asyncio.sleep(.5)

        await offer("expired")
        old = await arm()
        await tv.event("photo", photo=None)
        await disconnected(*old)
        assert not tv.calls.read_text()

        for video in (False, True):
            identifier = "video" if video else "photo"
            await offer(identifier, video)
            _, writer = await arm()
            await reply(writer, b"share\n")
            await tv.expect("photo.approve", {"id": identifier})
            await tv.event("photo", photo=dict(id=identifier, phase="receiving", video=video, percent=15))
            await tv.keys("Return", "F12")
            assert attempts.empty() and not tv.calls.read_text()
            await tv.event("photo", photo=None)

        await tv.event("photo", photo=dict(id="screen", phase="offered", sender="test", screen=True))
        _, writer = await arm()
        await tv.keys("Return")
        assert not tv.calls.read_text(), "OK alone accepted a live screen"
        await reply(writer, b"share\n")
        await tv.expect("photo.approve", {"id": "screen"})
        await tv.event("photo", photo=None)

        await offer("keyboard")
        old = await arm()
        await tv.keys("F12")
        await disconnected(*old)
        await tv.expect("photo.approve", {"id": "keyboard"})
        print("Share approval purpose, offer binding, cancellation, retry, photo, video and F12 passed")


run(test)
