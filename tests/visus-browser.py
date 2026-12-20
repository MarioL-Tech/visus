"""Disposable Chrome with local fixture pages and an isolated Sway seat."""
import asyncio
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from unittest.mock import patch

from aiohttp import web
from visus_wayland import DASHBOARD, run

CORE = DASHBOARD.parent / "core"
sys.path.insert(0, str(CORE))
from server import Core
from transport import application


async def browser(tv):
    runtime = tv.root / "visus"
    runtime.mkdir()
    tv.env["SWAYSOCK"] = str(next(tv.root.glob("sway-ipc*.sock")))

    def script(name, command):
        path = tv.root / name
        path.write_text("#!/bin/sh\n" + command + "\n")
        path.chmod(0o700)

    script("visusctl", "exec " + shlex.join([sys.executable, "-B", str(CORE / "client.py")]) + ' "$@"')
    script("visus-browser-input", "exec " + shlex.join(
        [sys.executable, "-I", "-B", str(CORE.parent / "browser_input.py")]) + ' "$@"')
    for key in ("Up", "Down", "Left", "Right", "Escape"):
        script("key-" + key, "exec " + shlex.join(["visusctl", "handset.browser", json.dumps({"key": key})]))
    # Translate only the compositor calls into Sway equivalents. All bindings
    # run inside the private seat. Read only the dummy fixture title.
    adapter = tv.root / "adapter.py"
    adapter.write_text("""
import json, sys, subprocess
def sway(*args):
    return json.loads(subprocess.check_output(['swaymsg', '-r', *args]))
if sys.argv[1] == 'eval':
    enable = sys.argv[2] == 'visusBrowserKeys(true)'
    for key in ('Up', 'Down', 'Left', 'Right', 'Escape'):
        sway('bindsym '+key+' exec key-'+key
             if enable else 'unbindsym '+key)
else:
    def windows(tree):
        if tree.get('pid'):
            yield tree
        for child in tree.get('nodes', []):
            yield from windows(child)
    win = next((w for w in windows(sway('-t', 'get_tree')) if w['focused']), {})
    print(json.dumps({'pid':win.get('pid'), 'address':str(win.get('id'))}))
""")
    script("hyprctl", "exec " + shlex.join([sys.executable, str(adapter)]) + ' "$@"')
    page = tv.root / "dummy.html"
    page.write_text("""<title>start</title><form><input id="first" autofocus>
<input id="second" type="password"><button type="button" onclick="location.href='next.html'">Next</button></form>
<script>
document.querySelector("form").onsubmit = e => { e.preventDefault(); document.title="unexpected-submit"; };
document.addEventListener("focusin", e => document.title=e.target.id || "button");
setTimeout(() => {document.getElementById("first").focus(); document.title=document.activeElement.id}, 300);
document.oninput = e => document.title=e.target.value==="q" ? "inserted" : "unexpected-input";
</script>""")
    (tv.root / "next.html").write_text("<title>next-page</title>")

    def title(expected):
        tree = subprocess.check_output(["swaymsg", "-r", "-t", "get_tree"], env=tv.env)
        return ('"name":' + json.dumps(expected + " - Google Chrome")).encode() in tree.replace(b'": ', b'":')

    with patch.dict(os.environ, tv.env, clear=True):
        core = Core(runtime, tv.root / "config-dir")
        runner = web.AppRunner(application(core, CORE.parent / "remote", True), access_log=None, shutdown_timeout=.2)
        await runner.setup()
        await web.UnixSite(runner, str(runtime / "core.sock")).start()
        # Only the expected fixed entry points may launch Chrome. Replace
        # sign-in URLs with the local form before exec. Never touch the real bus.
        chrome = shutil.which("google-chrome-stable")
        assert chrome
        wrapper = tv.root / "google-chrome-stable"
        wrapper.write_text(f"""#!{sys.executable} -B
import os, sys
args = sys.argv[1:]
if args[-1] in ("https://accounts.spotify.com/en/login", "https://www.primevideo.com/"):
    args[-1] = {page.as_uri()!r}
elif args[-1] != {(CORE / "browser.html").as_uri()!r}:
    sys.exit(1)
os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + {str(tv.root / "no-bus")!r}
os.execv({chrome!r}, [{chrome!r}, "--disable-background-networking",
                       "--host-resolver-rules=MAP * ~NOTFOUND", *args])
""")
        wrapper.chmod(0o700)
        apps = core.media.apps

        async def keys(*buttons):
            await tv.keys(*buttons)
            await asyncio.sleep(.45)
        try:
            await core.handle("app.spotifySignIn", {}, True)
            await tv.wait_for(lambda: title("first"))
            tv.start("qs", "--path", str(DASHBOARD / "shell.qml"))
            await tv.wait_for(lambda: bool(core.subscribers))
            await asyncio.sleep(.65)
            # Sway drops keyboard focus if the last virtual keyboard disappears.
            # Attach one for this session only, after Chrome has started.
            seat = tv.start("wtype", "-s", "120000")
            await asyncio.sleep(.3)
            await keys("Down")
            assert title("second"), "forward focus"
            await keys("Up")
            assert title("first"), "reverse focus"
            await keys("Down")
            await keys("Right")
            assert core.handset.buttons == ["field"]
            await keys("Return", "Escape")
            assert title("second") and not core.overlays.current, "cancel"
            await keys("Right")
            await keys("Return", "Down", "Down", "Down", *(["Right"] * 5), "Return")
            assert title("inserted"), "masked dummy insertion"
            await keys("Down")
            assert title("button"), "focus button"
            await keys("Return")
            assert title("next-page"), "explicit activation"
            await keys("Escape")
            assert title("first") or title("button"), "history back"
            print("Chrome focus, cancel, masked dummy insertion, OK and Back passed")
            await core.handle("app.home", {}, True)
            assert not apps.active
            seat.terminate()
            seat.wait(timeout=3)
            await asyncio.sleep(.6)
            await core.handle("app.chromeSignIn", {"id": "prime"}, True)
            await tv.wait_for(lambda: title("first"))
            seat = tv.start("wtype", "-s", "120000")
            await asyncio.sleep(.5)
            await keys("Down")
            assert title("second") and apps.active == "prime"
            await keys("Right")
            await keys("Return", "Down", "Down", "Down", *(["Right"] * 5), "Return")
            assert title("inserted"), "Prime Video profile masked dummy insertion"
            await core.handle("app.home", {}, True)
            assert not apps.active and not apps.full_browser
            seat.terminate()
            seat.wait(timeout=3)
            await asyncio.sleep(.6)
            print("Prime Video sign-in profile, focus, masked dummy insertion and exit passed")
            # Launch through the actual Apps grid.
            await keys("Right", "Right", "Return")
            await keys("Down", "Right", "Right", "Right")
            await keys("Return")
            await tv.wait_for(lambda: title("Visus Browser"))
            await asyncio.sleep(.7)
            assert apps.active == "browser" and not apps.signing_in
            tv.start("wtype", "-s", "120000")
            await core.handle("handset.press", {"button": "menu"}, True)
            await asyncio.sleep(.7)
            await keys("Return")
            await tv.wait_for(lambda: core.handset.buttons == ["address"])
            await asyncio.sleep(.45)
            # Type about:blank with the same physical arrows used by the TV.
            alphabet = "1234567890qwertzuiopasdfghjklyxcvbnm._~-"

            def move(start, end):
                y, x = divmod(start, 10)
                row, col = divmod(end, 10)
                horizontal = ["Right" if col > x else "Left"] * abs(col-x)
                vertical = ["Down" if row > y else "Up"] * abs(row-y)
                return (vertical + horizontal if row < y else horizontal + vertical) + ["Return"]

            path = []
            cursor = 10
            for char in "about:blank":
                if char == ":":
                    path += move(cursor, 40) + move(40, 15) + move(15, 40)
                    cursor = 40
                else:
                    index = alphabet.index(char)
                    path += move(cursor, index)
                    cursor = index
            path += move(cursor, 45)
            await keys(*path)
            assert title("Visus Browser"), "address submitted before OK"
            await keys("Return")
            await tv.wait_for(lambda: title("about:blank"))
            await core.handle("app.home", {}, True)
            assert not apps.active
            print("Apps launcher, Chrome address review, explicit OK and Home passed")
        finally:
            await core.media.home()
            await runner.cleanup()


run(browser, replies=None)
