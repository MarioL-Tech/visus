"""Retired Menu typing and native field navigation with Core, Quickshell and Electron."""
import asyncio
import os
from pathlib import Path
import shlex
import sys
from unittest.mock import patch

from visus_display import require_private

require_private()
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

        async def remote(button):
            # Exercise the helper used by the physical Menu and Select bindings.
            proc = await asyncio.create_subprocess_exec(
                "bash", "-eu", str(DASHBOARD.parent / "wake-key.sh"), button,
                cwd=tv.root, env=dict(tv.env, VISUS_SHELL=str(DASHBOARD / "shell.qml")),
                stdout=asyncio.subprocess.DEVNULL)
            assert await proc.wait() == 0

        async def check(state):
            await tv.wait_for(lambda: core.overlays.current is None)
            await asyncio.sleep(.45)
            await tv.wait_for(lambda: (tv.root / "state").read_text() == state)

        try:
            await tv.wait_for(lambda: (tv.root / "ready").exists())
            tv.start("qs", "--path", str(DASHBOARD / "shell.qml"))
            await tv.wait_for(lambda: bool(core.subscribers))
            await remote("menu")
            await tv.wait_for(lambda: core.handset.menu_id and core.overlays.current)
            assert "keyboard" not in core.handset.buttons and "type" not in core.handset.buttons
            assert "Search keyboard" not in core.overlays.current["components"][0]["items"]
            await asyncio.sleep(.45)
            await tv.keys("Escape")
            await check("empty")
            print("No Menu search draft; dismissal left the field untouched")
            # Move into an opaque embedded prompt, then back one field.
            for action, choice, activate in [
                ("tab", "reject", False), ("tab", "accept", False), ("backtab", "reject", True),
                ("tab", "accept", True), ("tab", "prefs", True),
            ]:
                await remote("menu")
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
