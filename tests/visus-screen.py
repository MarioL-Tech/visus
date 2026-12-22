"""Private Wayland dashboard, real loopback TLS and a synthetic browser surface."""
import asyncio
import os
from pathlib import Path
import shlex
import ssl
import subprocess
import sys
from unittest.mock import patch

from aiohttp import web
from visus_wayland import DASHBOARD, run

VISUS = DASHBOARD.parent
sys.path.insert(0, str(VISUS / "core"))
from server import Core
from transport import application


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
    with patch.dict(os.environ, tv.env, clear=True):
        core = Core(runtime, tv.root / "config-dir")
        local, remote = [web.AppRunner(application(core, VISUS / "remote", unix),
                                       access_log=None, shutdown_timeout=.2) for unix in (True, False)]
        await local.setup()
        await remote.setup()
        await web.UnixSite(local, str(runtime / "core.sock")).start()
        await web.TCPSite(remote, "127.0.0.1", 0, ssl_context=tls).start()
        core.pairing.origin = "https://127.0.0.1:" + str(remote.addresses[0][1])
        (tv.root / "link").write_text(core.pairing.issue())

        def colour(rgb):
            ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "940,510 8x8", "-"], env=tv.env)
            # A browser may convert the canvas via YUV before sampling.
            return all(abs(a - b) <= 6 for a, b in zip(ppm[-192:], bytes.fromhex(rgb) * 64))

        try:
            tv.start("wtype", "-s", "45000")
            tv.start("qs", "--path", str(DASHBOARD / "shell.qml"))
            await tv.wait_for(lambda: bool(core.subscribers))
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
            await tv.wait_for(lambda: browser.poll() is not None)
            assert browser.returncode == 0
            warnings = (tv.root / "log").read_text(errors="replace").splitlines()
            assert not any("PhotoViewer.qml" in line and "TypeError" in line for line in warnings)
            print("Loopback TLS: TV approval, synthetic red/blue display, Back, cleanup and capture release passed")
            print("Offline event, silent stall, TV expiry, no auto-resume and Stop retry passed")
        finally:
            core.photos.close()
            await remote.cleanup()
            await local.cleanup()


run(screen, replies=None)
