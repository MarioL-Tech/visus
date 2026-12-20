"""Offline Menu → Search keyboard test with Core, Quickshell and Electron."""
import asyncio
import os
from pathlib import Path
import shlex
import sys
from unittest.mock import patch

from aiohttp import web
from visus_wayland import DASHBOARD, run

CORE = DASHBOARD.parent / "core"
sys.path.insert(0, str(CORE))
from server import Core
from transport import application


async def keyboard(tv):
    runtime = tv.root / "visus"
    runtime.mkdir()
    client = shlex.join([sys.executable, "-B", str(CORE / "client.py")])
    (tv.root / "visusctl").write_text(f'#!/bin/sh\nexec {client} "$@"\n')
    # Core's wtype must address only the temporary compositor.
    with patch.dict(os.environ, tv.env, clear=True):
        core = Core(runtime, tv.root / "config-dir")
        runner = web.AppRunner(application(core, CORE.parent / "remote", True), access_log=None, shutdown_timeout=.2)
        await runner.setup()
        await web.UnixSite(runner, str(runtime / "core.sock")).start()
        browser = tv.start("electron", "--ozone-platform=wayland", str(Path(__file__).with_suffix(".cjs").resolve()))
        core.media.apps.process = browser
        core.media.apps.current = "joyn"  # Exercise the web-player menu without contacting a provider.

        async def open_board():
            await core.handle("handset.press", {"button": "menu"}, True)
            await asyncio.sleep(.45)
            await tv.keys("Down", "Down", "Down", "Return")
            await tv.wait_for(lambda: core.handset.buttons == ["type"] and core.overlays.current)
            await asyncio.sleep(.3)

        async def check(state):
            await tv.wait_for(lambda: core.overlays.current is None)
            await asyncio.sleep(.45)
            await tv.wait_for(lambda: (tv.root / "state").read_text() == state)

        try:
            await tv.wait_for(lambda: (tv.root / "ready").exists())
            tv.start("qs", "--path", str(DASHBOARD / "shell.qml"))
            await tv.wait_for(lambda: bool(core.subscribers))
            await open_board()
            await tv.keys("Return", "Escape")
            await check("empty")
            await open_board()
            await tv.keys("Return", "Down", "Down", *(["Right"] * 7), "Return")  # qü
            await tv.keys("Up", "Up", *(["Left"] * 7), "Return")  # q
            await tv.keys("Down", "Down", "Down", *(["Right"] * 9), "Return")
            await check("inserted")
            await open_board()
            await tv.keys("Down", "Down", *(["Right"] * 9), "Return", "Down", "Return")
            await check("reopened")
            print("Search keyboard cancellation, UTF-8 insertion and reopening passed")
            # Move into an opaque embedded prompt, then back one field.
            for action, choice, activate in [
                ("tab", "reject", False), ("tab", "accept", False), ("backtab", "reject", True),
                ("tab", "accept", True), ("tab", "prefs", True),
            ]:
                await core.handle("handset.press", {"button": "menu"}, True)
                await asyncio.sleep(.45)
                await tv.keys(*(["Down"] * core.handset.buttons.index(action)), "Return")
                await check("focus-" + choice)
                if activate:
                    await tv.keys("Return")
                    await check("click-" + choice)
            print("Embedded dummy consent: Menu forward/back, Reject, Accept and Preferences passed")
        finally:
            await runner.cleanup()


run(keyboard, replies=None)
