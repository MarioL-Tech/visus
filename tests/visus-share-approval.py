"""Photo and video approvals on a private Wayland seat and fake receiver socket."""
import asyncio
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, require_private, run


async def test(tv, *, replay=False):
    tv.start("wtype", "-s", "90000")
    root = tv.calls.parent
    helper = root / "visus-share-approval"
    assert shutil.which(helper.name, path=tv.env["PATH"]) is None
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
    connections = 0
    commands = []
    delay_ready = False

    def trace():
        return (root / "log").read_text(errors="replace")

    def totals(expected):
        assert connections == expected and attempts.empty() and not tv.calls.read_text()
        assert not any(word in trace() for word in ("TypeError", "ReferenceError", "Binding loop",
                                                    "Invalid Core event", "stale callback changed"))
        print("Replay" if replay else "Unmodified dashboard",
              "connections:", connections, "inert commands:", commands, flush=True)

    async def connected(reader, writer):
        nonlocal connections
        connections += 1
        if not delay_ready:
            writer.write(b"ready\n")
            await writer.drain()
        attempts.put_nowait((reader, writer))

    async def expect(action, identifier):
        await tv.expect("photo." + action, {"id": identifier})
        commands.append((action, identifier))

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
                       saver=0, timeout=0, textSize=100), remoteEnabled=True, active="")
        await tv.event("photo", photo=dict(id="waiting", phase="waiting"))
        await tv.keys("Return", "F12")
        # A failed exec can signal neither started nor exited. Back must
        # release the attempt before the next offer, even before timeout.
        missing = root / "uninstalled"
        helper.rename(missing)
        await offer("A")
        await tv.keys("Return", "Escape")
        await expect("close", "A")
        await tv.event("photo", photo=None)
        missing.rename(helper)
        await offer("B")
        assert connections == 0 and not tv.calls.read_text()
        await tv.keys("Return")
        try:
            _, writer = await asyncio.wait_for(attempts.get(), 3)
        except TimeoutError:
            raise AssertionError(("fresh B after failed A", connections, commands)) from None
        assert connections == 1
        assert not tv.calls.read_text()
        await reply(writer, b"share\n")
        await expect("approve", "B")
        await tv.event("photo", photo=None)

        # A second failed start, this time without leaving the offer.
        helper.rename(missing)
        await offer("retry")
        await tv.keys("Return")
        if replay:
            await asyncio.sleep(1)
            await tv.wait_for(lambda: "share retry visible" in trace())
        else:
            await asyncio.sleep(5.5)
        missing.rename(helper)
        await asyncio.sleep(.35)
        assert connections == 1 and not tv.calls.read_text()
        delay_ready = not replay
        _, writer = await arm()
        if delay_ready:
            # Once started, the existing share receiver owns the wait.
            await asyncio.sleep(5.3)
            await tv.keys("Return")
            assert connections == 2 and not tv.calls.read_text()
            writer.write(b"ready\n")
            await writer.drain()
        await asyncio.sleep(.35)
        assert not tv.calls.read_text()
        await reply(writer, b"share\n")
        await expect("approve", "retry")
        await tv.event("photo", photo=None)
        if replay:
            assert trace().count("share replay A B") == trace().count("share replay retry retry") == 1
            totals(2)
            return
        delay_ready = False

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
            await expect("close", "decline")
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
            await expect("approve", identifier)
            await tv.event("photo", photo=dict(id=identifier, phase="receiving", video=video, percent=15))
            await tv.keys("Return", "F12")
            assert attempts.empty() and not tv.calls.read_text()
            await tv.event("photo", photo=None)

        await tv.event("photo", photo=dict(id="screen", phase="offered", sender="test", screen=True))
        _, writer = await arm()
        await tv.keys("Return")
        assert not tv.calls.read_text(), "OK alone accepted a live screen"
        await reply(writer, b"share\n")
        await expect("approve", "screen")
        await tv.event("photo", photo=None)

        await offer("keyboard")
        old = await arm()
        await tv.keys("F12")
        await disconnected(*old)
        await expect("approve", "keyboard")
        await asyncio.sleep(.35)
        totals(14)
        print("Share approval purpose, offer binding, cancellation, retry, photo, video and F12 passed")


# First exercise real cancellation and destruction, including failed exec.
run(test)

# Keep the two failed clients alive only in a separate disposable copy.
# Replay their signals against real, freshly started fake helpers, both
# after changing offers and on a second attempt for the very same ID.
require_private()
with TemporaryDirectory() as directory:
    root = Path(directory)
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DASHBOARD / name, root / name)
    viewer = root / "PhotoViewer.qml"
    source = viewer.read_text().replace("id: viewer", """id: viewer
    property var old: null
    function replay(client) {
        if (!old) return
        const retired = old
        old = null
        retired.startup.triggered()
        retired.started()
        retired.stdout.read("ready")
        if (retired.launched || retired.ready) throw Error("stale callback changed retired client")
        retired.ready = true
        retired.exited(0, 0)
        if (approval !== client || retry || client.ready || !client.current())
            throw Error("stale callback changed new client")
        console.log("share replay", retired.identifier, client.identifier)
        retired.destroy()
    }""")
    source = source.replace("client.destroy()", "if (!client.launched) old = client; else client.destroy()")
    source = source.replace("launched = true", "launched = true; viewer.replay(check)")
    source = source.replace("text: viewer.mirroring && viewer.phase", """
            onTextChanged: if (visible && text.startsWith("No approval.") && viewer.offer === "retry")
                console.log("share retry visible")
            text: viewer.mirroring && viewer.phase""")
    viewer.write_text(source)
    with patch("visus_wayland.DASHBOARD", root):
        run(lambda tv: test(tv, replay=True))
