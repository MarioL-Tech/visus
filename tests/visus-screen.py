"""Private Wayland dashboard, real loopback TLS and a synthetic browser surface."""
import asyncio
import os
from pathlib import Path
import shlex
import ssl
import subprocess
import sys
from unittest.mock import Mock, patch

from visus_display import require_private

require_private()
import aiohttp
from aiohttp import web
from visus_wayland import DASHBOARD, player, run

VISUS = DASHBOARD.parent
sys.path.insert(0, str(VISUS / "core"))
from server import Core
from transport import application


async def interrupted_photo(tv, core, cert, colour, commands):
    """Hold the last authenticated chunk while the TV ends the transfer."""
    def focused(index):
        strip = subprocess.check_output(
            ["grim", "-t", "ppm", "-g", f"{137 + 182 * index},950 158x4", "-"], env=tv.env)
        return strip.count(bytes.fromhex("83f7d1")) > 500

    def progress():
        rail = subprocess.check_output(
            ["grim", "-t", "ppm", "-g", "1333,262 282x4", "-"], env=tv.env)
        return rail.count(bytes.fromhex("83f7d1"))

    def approval_visible():
        # The long mint decline/expiry hint extends well beyond the
        # short waiting-screen hint. Do not send F12 to a loading page.
        hint = subprocess.check_output(
            ["grim", "-t", "ppm", "-g", "1050,615 260x155", "-"], env=tv.env)
        return hint.count(bytes.fromhex("83f7d1")) > 50

    core.pairing.issue()
    token = core.pairing.redeem(core.pairing.code)
    sender, = (await core.pairing.local("status"))["devices"]
    pixels = bytes.fromhex("ff0000") * (512 * 320)
    receiver = core.photos
    async with aiohttp.ClientSession(core.pairing.origin, headers={"Authorization": "Bearer " + token},
                                     connector=aiohttp.TCPConnector(ssl=ssl.create_default_context(cafile=cert))) as client:
        await tv.wait_for(lambda: focused(0))
        await tv.keys("Right")
        await tv.wait_for(lambda: focused(1))
        for end in ("complete", "home", "revoke"):
            await tv.wait_for(lambda: progress() > 240)
            before = progress()
            await core.handle("photo.open", {}, True)
            reply = await client.post("/api/v1/photo/offer", json={"width": 512, "height": 320})
            assert reply.status == 200
            offer = await reply.json()
            await tv.wait_for(approval_visible)
            assert not focused(1)
            try:
                core.present_picks({"cards": [{"title": "Snow Moon", "reason": "Quiet skies."}]})
            except web.HTTPConflict:
                pass
            else:
                raise AssertionError("Picks displaced an incoming approval")
            assert not core.overlay("status", {})["overlay"]
            await tv.keys("F12")
            await tv.wait_for(lambda: receiver.phase == "receiving")
            path = Path(receiver.file.name)

            async def chunk(offset):
                return await client.post("/api/v1/photo/chunk",
                    headers={"X-Visus-Photo": offer["id"], "X-Visus-Offset": str(offset)},
                    data=pixels[offset:offset + offer["chunk"]])

            last = len(pixels) - offer["chunk"]
            for offset in range(0, last, offer["chunk"]):
                assert (await chunk(offset)).status == 200
            assert receiver.offset == last and path.exists()
            if end == "complete":
                assert (await chunk(last)).status == 200
                await tv.wait_for(lambda: colour("ff0000"))
                shown = receiver.snapshot()
                await tv.keys("Escape")
            else:
                pending, release = asyncio.Event(), asyncio.Event()
                original = web.Request.read

                async def hold(request):
                    data = await original(request)
                    if request.path == "/api/v1/photo/chunk":
                        pending.set()
                        await asyncio.wait_for(release.wait(), 6)
                    return data

                with patch.object(web.Request, "read", hold):
                    task = asyncio.create_task(chunk(last))
                    try:
                        await asyncio.wait_for(pending.wait(), 2)
                        if end == "home":
                            await tv.keys("Home")
                        else:
                            await core.handle("remote.revokeOne", {"id": sender["id"]}, True)
                        await tv.wait_for(lambda: not receiver.phase)
                        assert not path.exists()
                    finally:
                        release.set()
                        late = await task
                    assert late.status == (410 if end == "home" else 401)
            await tv.wait_for(lambda: focused(1))
            assert not receiver.phase and not path.exists()
            # A delayed private event would cover Home even if the old
            # image can no longer be loaded. A fresh key must move focus.
            core.emit("photo", private=True, photo=shown)
            await tv.keys("Right")
            await tv.wait_for(lambda: focused(2))
            assert not colour("ff0000")
            await tv.keys("Left")
            await tv.wait_for(lambda: focused(1))
            await tv.wait_for(lambda: progress() > before)
            assert not commands, "Transfer sent a player command"
            assert not list(receiver.runtime.glob("visus-photo-*"))
            assert core.media.spotify_pid == 4242 and not core.media.mock_calls
    print("Photo: visible control, pending Home/revoke, late chunks, Picks priority, focus and parked player passed")


async def screen(tv):
    runtime = tv.root / "visus"
    runtime.mkdir()
    client = shlex.join([sys.executable, "-B", str(VISUS / "core/client.py")])
    (tv.root / "visusctl").write_text(f'#!/bin/sh\nexec {client} "$@"\n')
    cert, key = tv.root / "cert", tv.root / "key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-days", "1", "-keyout", key, "-out", cert], check=True, stderr=subprocess.PIPE)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    with patch.dict(os.environ, tv.env, clear=True), patch("systeminfo.CONFIG", tv.root / "config-dir"):
        core = Core(runtime, tv.root / "config-dir")
        local, remote = [web.AppRunner(application(core, VISUS / "remote", unix),
                                       access_log=None, shutdown_timeout=.2) for unix in (True, False)]
        await local.setup()
        await remote.setup()
        await web.UnixSite(local, str(runtime / "core.sock")).start()
        await web.TCPSite(remote, "127.0.0.1", 0, ssl_context=tls).start()
        core.pairing.origin = "https://127.0.0.1:" + str(remote.addresses[0][1])
        photo_only = "--photo" in sys.argv
        if photo_only:
            core.remote_enabled = True
            core.media = Mock(active="", spotify_pid=4242, lock=asyncio.Lock())
            core.media.apps.signing_in = core.media.apps.full_browser = False
        else:
            (tv.root / "link").write_text(core.pairing.issue())

        def colour(rgb):
            ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "940,510 8x8", "-"], env=tv.env)
            # A browser may convert the canvas via YUV before sampling.
            return all(abs(a - b) <= 6 for a, b in zip(ppm[-192:], bytes.fromhex(rgb) * 64))

        try:
            tv.start("wtype", "-s", "45000")
            tv.start("qs", "--path", str(DASHBOARD / "shell.qml"))
            await tv.wait_for(lambda: bool(core.subscribers))
            if photo_only:
                core.emit("preferences", preferences=dict(homeLayout="dock", animations=False,
                                                           wallpaper="solid", saver=0))
                commands = []
                bus, _ = await player(tv.env["DBUS_SESSION_BUS_ADDRESS"], core.media.spotify_pid, commands)
                try:
                    await interrupted_photo(tv, core, cert, colour, commands)
                finally:
                    bus.disconnect()
                return
            browser = tv.start("env", "DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent", "electron",
                               "--ozone-platform=wayland", str(Path(__file__).with_suffix(".cjs").resolve()))
            await tv.wait_for(lambda: bool(core.pairing.devices))
            await core.handle("screen.open", {}, True)
            (tv.root / "ready").touch()
            await tv.wait_for(lambda: core.photos.phase == "offered")
            await asyncio.sleep(.8)
            assert core.photos.file is None and not (tv.root / "capture").exists()
            await tv.keys("Escape")
            await tv.wait_for(lambda: not core.photos.phase)
            for attempt in ("retry", "again"):
                await core.handle("screen.open", {}, True)
                (tv.root / attempt).touch()
                await tv.wait_for(lambda: core.photos.phase == "offered")
                if attempt == "retry":
                    await tv.keys("F12")
                    await tv.wait_for(lambda: not core.photos.phase)
                    assert not list(runtime.glob("visus-photo-*"))
            await tv.keys("F12")
            await tv.wait_for(lambda: core.photos.phase == "live")
            await tv.wait_for(lambda: colour("ff0000"))
            first = Path(core.photos.file.name)
            # Keep one still slide past the five-second receiver timeout.
            initial = core.photos.offset
            start = asyncio.get_running_loop().time()
            while asyncio.get_running_loop().time() - start < 5.5:
                await asyncio.sleep(.1)
                core.photos.expire()
                assert core.photos.phase == "live", "Stationary screen expired"
            extra = core.photos.offset - initial
            print("Still slide: initial bytes", initial, "additional payload bytes", extra)
            assert 0 < extra <= 32, "Static slide retransmitted or not acknowledged"
            assert first.exists() and colour("ff0000")
            (tv.root / "corner").touch()
            await tv.wait_for(lambda: not first.exists())
            pixels = Path(core.photos.file.name).read_bytes()
            red, green, blue = pixels[-3:]
            assert green > 240 and max(red, blue) < 15, "Missed a change at the lower right"
            assert colour("ff0000"), "Unchanged slide centre should still be red"
            (tv.root / "blue").touch()
            await tv.wait_for(lambda: colour("0000ff"))
            badge = subprocess.check_output(["grim", "-t", "ppm", "-g", "1500,27 400x75", "-"], env=tv.env)
            assert badge.count(bytes.fromhex("b02138")) > 2500, "Missing live sharing indicator"
            assert len(list(runtime.glob("visus-photo-*"))) == 1
            await tv.keys("Escape")
            await tv.wait_for(lambda: not core.photos.phase)
            assert not list(runtime.glob("visus-photo-*"))
            for mode in ("offline", "stall"):
                await core.handle("screen.open", {}, True)
                (tv.root / mode).touch()
                await tv.wait_for(lambda: core.photos.phase == "offered" or browser.poll() is not None)
                assert browser.poll() is None
                await tv.keys("F12")
                await tv.wait_for(lambda: core.photos.phase == "live")
                async with asyncio.timeout(8):
                    while core.photos.phase:
                        assert browser.poll() is None, "Sender failed during " + mode
                        core.photos.expire()
                        await asyncio.sleep(.1)
                assert not list(runtime.glob("visus-photo-*"))
                await tv.wait_for(lambda: not colour("0000ff"))
                (tv.root / (mode + "-expired")).touch()

            # Only disposable pairings in this private Core. A different
            # browser losing access must not interrupt the active sender.
            sender, = (await core.pairing.local("status"))["devices"]
            core.pairing.issue()
            core.pairing.redeem(core.pairing.code)
            other, = [d for d in (await core.pairing.local("status"))["devices"] if d != sender]
            await core.handle("screen.open", {}, True)
            (tv.root / "revoke").touch()
            await tv.wait_for(lambda: core.photos.phase == "offered")
            await tv.keys("F12")
            # The canvas repaints blue continuously after the corner test.
            # Wait out the first red frame from the simulated chooser.
            await tv.wait_for(lambda: (tv.root / "presenting").exists() and colour("0000ff"))
            remaining = await core.handle("remote.revokeOne", {"id": other["id"]}, True)
            assert remaining["devices"] == [sender]
            offset = core.photos.offset
            await tv.wait_for(lambda: core.photos.offset > offset)
            assert core.photos.phase == "live" and colour("0000ff")
            remaining = await core.handle("remote.revokeOne", {"id": sender["id"]}, True)
            assert not remaining["devices"] and not core.photos.phase
            assert not list(runtime.glob("visus-photo-*"))
            await tv.wait_for(lambda: not colour("0000ff"))
            await tv.wait_for(lambda: browser.poll() is not None)
            assert browser.returncode == 0
            print("Unrelated revocation preserved the stream; sender removal cleared TV, capture and pairing")
            warnings = (tv.root / "log").read_text(errors="replace").splitlines()
            assert not any("PhotoViewer.qml" in line and "TypeError" in line for line in warnings)
            print("Loopback TLS: TV approval, synthetic red/blue display, Back, cleanup and capture release passed")
            print("Offline event, silent stall, TV expiry, no auto-resume and Stop retry passed")
        finally:
            core.photos.close()
            await remote.cleanup()
            await local.cleanup()


run(screen, replies=None)
