"""Disposable Chrome with local fixture pages and isolated Wayland seats."""
import asyncio
import json
import os
from pathlib import Path
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import time
from unittest.mock import patch

from visus_display import require_private

require_private()
from aiohttp import web
from visus_wayland import DASHBOARD, run

RETURN = sys.argv[1:] == ["--spotify-return"]
YOUTUBE = sys.argv[1:] == ["--youtube"]
HYPRLAND = RETURN or YOUTUBE or sys.argv[1:] == ["--hyprland-signin"]
CORE = DASHBOARD.parent / "core"
sys.path.insert(0, str(CORE))
from server import Core
from mpris import PlaybackError
from transport import application


async def attach_pointer(tv):
    # Keep one virtual pointer attached. Short-lived wlrctl processes can
    # disappear before Chrome has bound a pointer on a headless Wayland seat.
    reader, writer = await asyncio.open_unix_connection(tv.root / tv.env["WAYLAND_DISPLAY"])

    def request(obj, opcode, payload):
        writer.write(struct.pack("=II", obj, ((len(payload) + 8) << 16) | opcode) + payload)

    request(1, 1, struct.pack("=I", 2))  # wl_display.get_registry
    interface = b"zwlr_virtual_pointer_manager_v1\0"
    while True:
        obj, header = struct.unpack("=II", await asyncio.wait_for(reader.readexactly(8), 2))
        data = await reader.readexactly((header >> 16) - 8)
        if obj == 2 and data[8:8+len(interface)] == interface:
            request(2, 0, data[:8] + interface.ljust((len(interface) + 3) & ~3, b"\0") + struct.pack("=II", 1, 3))
            break
    request(3, 0, struct.pack("=II", 0, 4))  # create_virtual_pointer on default seat
    await writer.drain()
    await asyncio.sleep(.35)

    def move(x, y):
        request(4, 1, struct.pack("=IIIII", 1, x, y, 1920, 1080))
        request(4, 4, b"")

    def click():
        for state in (1, 0):
            request(4, 2, struct.pack("=III", 2, 272, state))
            request(4, 4, b"")

    return writer, move, click


def attach_receiver(tv):
    """One private Wayland virtual keyboard across Settings and all taps."""
    channel = socket.socket(socket.AF_UNIX)
    channel.settimeout(2)
    channel.connect(str(tv.root / tv.env["WAYLAND_DISPLAY"]))

    def pack(*values):
        return struct.pack("=" + "I" * len(values), *values)

    def request(obj, opcode, data):
        return pack(obj, ((8 + len(data)) << 16) | opcode) + data

    channel.sendall(request(1, 1, pack(2)))  # wl_display.get_registry
    interfaces = (b"wl_seat", b"zwp_virtual_keyboard_manager_v1")
    globals_by_name = {}
    while len(globals_by_name) < len(interfaces):
        obj, header = struct.unpack("=II", channel.recv(8, socket.MSG_WAITALL))
        body = channel.recv((header >> 16) - 8, socket.MSG_WAITALL)
        name = body[8:-4].rstrip(b"\0")
        if obj == 2 and name in interfaces:
            globals_by_name[name] = body[:-4]
    for number, name in enumerate(interfaces, 3):
        channel.sendall(request(2, 0, globals_by_name[name] + pack(1, number)))
    channel.sendall(request(4, 0, pack(3, 5)))  # create_virtual_keyboard
    keymap = subprocess.check_output(["xkbcli", "compile-keymap", "--layout", "de"], env=tv.env) + b"\0"
    with os.fdopen(os.memfd_create("test-keymap"), "wb") as fd:
        fd.write(keymap)
        fd.flush()
        channel.sendmsg([request(5, 0, pack(1, len(keymap)))],
                        [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", fd.fileno()))])

    async def tap(code, settle=.65):
        for state in (1, 0):
            stamp = int(time.monotonic() * 1000) & 0xffffffff
            channel.sendall(request(5, 1, pack(stamp, code, state)))
            await asyncio.sleep(.13)
        await asyncio.sleep(settle)

    return channel, tap


def keyboard_visible(tv):
    # Private 1080p fixture: the white page must remain visible through
    # 60% of the display, with the selected Q below it.
    def sample(region, color):
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", region, "-"], env=tv.env)
        return ppm.endswith(bytes.fromhex(color) * 16)
    return sample("474,798 4x4", "83f7d1") and sample("960,644 4x4", "ffffff")


async def first_input(tv, core, keys, title, marker):
    apps = core.media.apps
    receiver, tap = attach_receiver(tv)
    ok, right, down, up, left, back, home = 353, 106, 108, 103, 105, 158, 172
    ready = tv.root / "keys-ready"
    settings = tv.root / "apps-loaded"

    def focused():
        return json.loads(subprocess.check_output(["hyprctl", "-j", "activewindow"], env=tv.env))["pid"]

    core.remote_enabled = True
    core.emit("snapshot", private=True, remoteEnabled=True)
    with receiver:
        for code in (ok, right, down, up, left, back, home):
            # Home is a layer surface, not a focused Sway tree client.
            await tv.wait_for(lambda: json.loads(subprocess.check_output(
                ["qs", "ipc", "-p", str(DASHBOARD / "shell.qml"), "call", "screensaver", "status"],
                env=tv.env, timeout=3))["dashboard"])
            await asyncio.sleep(.5)
            core.emit("navigate", private=True, page="settings")
            await asyncio.sleep(.4)
            settings.unlink(missing_ok=True)
            for key in (down, right, 28):  # KEY_ENTER
                await tap(key, .1)
            await tv.wait_for(settings.exists)
            await asyncio.sleep(.3)
            for key in (*([down] * 6), 28, right):
                await tap(key, .1)
            ready.unlink(missing_ok=True)
            if code == ok:
                (tv.root / "slow-start").touch()
            await keys("F12")  # local fixture approval, not a physical hold
            await tv.wait_for(ready.exists)
            await tv.wait_for(lambda: apps._signin_helper is None)
            await asyncio.sleep(5.2)
            proc = apps.process
            assert apps.signing_in and proc and proc.returncode is None, ("before input", code, proc and proc.returncode)
            assert title("first") and focused() == proc.pid
            await tap(code)
            assert apps._first_control, ("no control reached Core", code)
            if code == right:
                await tv.wait_for(lambda: keyboard_visible(tv))
                assert core.handset.buttons == ["field"] and core.overlays.current
                await tap(back)
                assert not core.overlays.current and title("first")
            if code not in (back, home):
                assert apps.signing_in and proc.returncode is None and focused() == proc.pid, (
                    "after input", code, proc.returncode)
                assert not title("unexpected-submit")
                if code == down:
                    assert title("second")
                await tap(home)
            await tv.wait_for(lambda: apps.process is None)
            assert proc.returncode in (0, -15) and marker.read_text() == "unchanged"
            print("Settings first input passed", code, "exit", proc.returncode)


def sway_bindings(tv, script):
    tv.env["SWAYSOCK"] = str(next(tv.root.glob("sway-ipc*.sock")))

    for key in ("Up", "Down", "Left", "Right", "Escape"):
        script("key-" + key, "exec " + shlex.join(["visusctl", "handset.browser", json.dumps({"key": key})]))
    for key, action in [("Home", "home"), ("XF86HomePage", "home"), ("XF86Select", "ok"),
                        ("XF86Back", "back"), ("Menu", "menu")]:
        subprocess.run(["swaymsg", "bindsym", key, "exec", "visus-wake-key", action],
                       env=tv.env, check=True, stdout=subprocess.DEVNULL)
    # Translate only the compositor calls into Sway equivalents. All bindings
    # run inside the private seat. Read only the dummy fixture title.
    adapter = tv.root / "adapter.py"
    adapter.write_text("""
import json, sys, subprocess
def sway(*args):
    return json.loads(subprocess.check_output(['swaymsg', '-r', *args]))
if sys.argv[1:] == ['eval', 'visusTogglePointer()']:
    from pathlib import Path
    pointer = Path.home() / 'pointer'
    if pointer.exists():
        pointer.unlink()
        sway('bindsym --whole-window button1 nop')
    else:
        sway('unbindsym --whole-window button1')
        pointer.touch()
    print('ok')
elif sys.argv[1] == 'eval':
    enable = sys.argv[2] == 'visusBrowserKeys(true)'
    import os
    marker = os.path.join(os.environ['HOME'], 'fail-first-enable')
    if enable and os.path.exists(marker):
        os.unlink(marker)
        sys.exit(1)
    marker = os.path.join(os.environ['HOME'], 'fail-first-disable')
    if not enable and os.path.exists(marker):
        os.unlink(marker)
        open(marker + '.pending', 'w').close()
        print("error: simulated failure")
        sys.exit(0)
    for key in ('Up', 'Down', 'Left', 'Right', 'Escape'):
        sway('bindsym '+key+' exec key-'+key
             if enable else 'unbindsym '+key)
    if enable:
        open(os.path.join(os.environ['HOME'], 'keys-ready'), 'w').close()
    if not enable and os.path.exists(marker + '.pending'):
        os.unlink(marker + '.pending')
    print('ok')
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


async def start_hyprland(tv, script):
    # Isolate all session startup hooks. Never start the host dashboard,
    # change the display mode or import variables into a real service manager.
    for name in ("visus-display", "visus-dashboard", "dbus-update-activation-environment",
                 "hyprpm", "hyprland-update-screen", "xdg-mime"):
        script(name, "exit 0")
    (tv.root / "hyprctl").unlink()  # use the real IPC client in this private session
    tv.env.update(XDG_CONFIG_HOME=str(tv.root), XDG_CACHE_HOME=str(tv.root),
                  AQ_DRM_DEVICES="/dev/null", HYPRLAND_NO_SD_NOTIFY="1")
    parent = tv.env["WAYLAND_DISPLAY"]
    instance = tv.start("Hyprland", "-c", str(CORE.parent / "hyprland.lua"))
    await tv.wait_for(lambda: any(tv.root.glob("hypr/*/.socket.sock")))
    child = next(tv.root.glob("hypr/*/.socket.sock"))
    tv.env["HYPRLAND_INSTANCE_SIGNATURE"] = child.parent.name
    await tv.wait_for(lambda: any(p.is_socket() and p.name != parent for p in tv.root.glob("wayland-*")))
    tv.env["WAYLAND_DISPLAY"] = next(p.name for p in tv.root.glob("wayland-*") if p.is_socket() and p.name != parent)
    assert instance.poll() is None
    errors = subprocess.check_output(["hyprctl", "-j", "configerrors"], env=tv.env, timeout=5)
    assert not any(json.loads(errors)), errors


async def youtube_relaunch(tv, core):
    """A fullscreen window can still contain an offset Chrome surface."""
    page = tv.root / "youtube.html"
    page.write_text("""<style>html { background: linear-gradient(to right, #ff00ff 50%, #00ffff 50%) }</style>
<script>
if (navigator.userAgent.includes("SMART-TV")) document.title = "ready";
onkeydown = event => document.title = event.key;
</script>""")
    apps = core.media.apps
    receiver, tap = attach_receiver(tv)

    def focused(title):
        win = json.loads(subprocess.check_output(["hyprctl", "-j", "activewindow"], env=tv.env))
        return win.get("pid") == apps.process.pid and win.get("title") == title

    def fills_screen():
        frame = subprocess.check_output(["grim", "-t", "ppm", "-"], env=tv.env)
        _, size, _, pixels = frame.split(b"\n", 3)
        width, height = map(int, size.split())
        for x, color in ((12, "ff00ff"), (width - 13, "00ffff")):
            # Avoid the compositor's top-right status overlay.
            for y in (height // 4, 3 * height // 4):
                offset = 3 * (y * width + x)
                if pixels[offset:offset+3] != bytes.fromhex(color):
                    return False
        return True

    with receiver:
        for _ in range(2):
            await core.handle("app.launch", {"id": "youtube"}, True)
            async with asyncio.timeout(16):
                while not focused("ready"):
                    await asyncio.sleep(.15)
            assert apps.navigation is None
            await tv.wait_for(fills_screen)
            for code, key in ((106, "ArrowRight"), (353, "Enter"), (158, "Escape")):
                await tap(code)
                await tv.wait_for(lambda: focused(key))
            assert fills_screen()
            await tap(172)  # Home
            await tv.wait_for(lambda: not apps.active)
    print("YouTube kiosk edges, native Right/OK/Back, Home and relaunch passed")


async def signin_back(tv, core, marker):
    """Use the packaged compositor, production Lua and real wtype keymaps."""
    apps = core.media.apps
    receiver, tap = attach_receiver(tv)
    ok, down, up, left, right, back, menu, escape, home = 353, 108, 103, 105, 106, 158, 139, 1, 172

    def focused(expected):
        window = json.loads(subprocess.check_output(["hyprctl", "-j", "activewindow"], env=tv.env))
        return (apps.signing_in and window.get("pid") == apps.process.pid
                and window.get("title") == expected + " - Google Chrome")

    with receiver:
        await asyncio.sleep(.8)
        for exit_key in (escape, back, home):
            await core.handle("app.spotifySignIn", {}, True)
            proc = apps.process
            await tv.wait_for(lambda: focused("first"))
            await asyncio.sleep(.5)
            if exit_key == escape:
                # The old binding read wtype's Tab as Escape, triggering a
                # second Core request from a single Down on the receiver.
                with patch.object(core, "handle", wraps=core.handle) as dispatch:
                    await tap(down)
                    assert focused("second"), ("Down lost Chrome", proc.returncode)
                    await tap(up)
                    assert focused("first")
                    for opener, cancel in ((right, back), (menu, escape), (right, escape), (menu, back)):
                        await tap(opener)
                        assert core.overlays.current and core.overlays.current["focus"]
                        assert (core.handset.buttons == ["field"]) == (opener != menu)
                        await tap(cancel)
                        assert not core.overlays.current and focused("first")
                    routes = [call.args[1]["key"] for call in dispatch.await_args_list
                              if call.args[0] == "handset.browser"]
                    assert routes == ["Down", "Up", "Right", "Right"], routes
                    # Done inserts a dummy q via wtype after the panel has
                    # released focus and the Escape binding is active again.
                    await tap(right)
                    for key in (ok, down, down, down, right, right, right, right, right, ok):
                        await tap(key, .1)
                    await tv.wait_for(lambda: focused("inserted") and not core.overlays.current)
                print("Hyprland Down/Up, panel dismissal and dummy insertion kept Chrome focused")
                await tap(down)
                await tap(down)
                assert focused("button")
                await tap(ok)
                await tv.wait_for(lambda: focused("next-page"))
                await tap(left)  # Alt+Left must release Alt before Escape.
            elif exit_key == back:
                await tap(menu)
                await core.handset.choose(dict(id=core.handset.menu_id, revision=1, component="buttons",
                                               value=core.handset.buttons.index("nextTab")))
            elif exit_key == home:
                await tap(right)
                assert core.overlays.current and core.handset.buttons == ["field"]
            assert apps.signing_in and proc.returncode is None
            await tap(exit_key)
            await tv.wait_for(lambda: apps.process is None)
            assert proc.returncode in (0, -15) and marker.read_text() == "unchanged"
            print("Hyprland deliberate exit passed", exit_key, "status", proc.returncode)
            await asyncio.sleep(.5)


async def spotify_return(tv, core):
    """Local only: the managed player must see a fresh HttpOnly cookie."""
    import apps
    import io
    import wave
    server = web.Application()
    returned = asyncio.Event()
    signed_in = asyncio.Event()
    async def player(request):
        if request.cookies.get("fixture") == "yes":
            returned.set()
        return web.Response(content_type="text/html", text="""
            <div id="main"><main><button data-testid="login-button">Login</button></main></div>
            <script>
              if (typeof window.visusLoginPrompt !== "undefined") document.body.replaceChildren();
              const audio = new Audio("/silence.wav");
              window.addEventListener("keydown", e => {
                if (e.key === "F8") audio.play();
              });
              const ready = setInterval(() => {
                if (document.querySelector("#visus-login:not([hidden])")) {
                  clearInterval(ready);
                  document.title = "Fixture ready";
                }
              }, 50);
            </script>""")
    async def signin(request):
        reply = web.Response(text="Synthetic sign-in")
        reply.set_cookie("fixture", "yes", max_age=600, httponly=True)
        signed_in.set()
        return reply

    body = io.BytesIO()
    with wave.open(body, "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", ""))
        stream.writeframes(bytes(8000 * 2 * 60))
    (tv.root / "Music").mkdir(exist_ok=True)
    (tv.root / "Music/test.wav").write_bytes(body.getvalue())

    async def silence(request):
        return web.Response(body=body.getvalue(), content_type="audio/wav")

    server.router.add_get("/silence.wav", silence)
    server.router.add_get("/", player)
    server.router.add_get("/signin", signin)
    runner = web.AppRunner(server, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    origin = "http://127.0.0.1:" + str(runner.addresses[0][1])
    (tv.root / "fixture-origin").write_text(origin)
    read = Path.read_text
    def local_source(path, *args, **kwargs):
        text = read(path, *args, **kwargs)
        return text.replace("https://open.spotify.com", origin) if path.suffix == ".js" else text
    core.remote_enabled = True
    core.emit("snapshot", private=True, remoteEnabled=True)
    clients = core.media.apps
    worker = asyncio.create_task(core.poll())
    receiver, tap = attach_receiver(tv)
    try:
        with receiver, patch.dict(apps.CLIENTS, spotify=("Spotify", origin + "/")), patch.object(Path, "read_text", local_source):
            await core.handle("app.launch", {"id":"spotify"}, True)
            # Chrome startup can outlast a fixed delay on a busy build host.
            def ready():
                win = json.loads(subprocess.check_output(["hyprctl", "-j", "activewindow"], env=tv.env))
                return win.get("pid") == clients.process.pid and win.get("title", "").startswith("Fixture ready")

            async with asyncio.timeout(15):
                while not ready():
                    await asyncio.sleep(.15)
            await tap(106)  # Right: sidebar
            await tap(353)  # OK: request only
            await tv.wait_for(lambda: (tv.root / "apps-loaded").exists())
            await asyncio.sleep(.5)
            assert not clients.active and not returned.is_set()
            await tv.keys("F12")
            await tv.wait_for(lambda: clients.signing_in and clients._signin_helper is None)
            await asyncio.wait_for(signed_in.wait(), 12)
            assert clients.navigation is None
            from aiohttp.web import HTTPForbidden
            try:
                await core.handle("input.key", {"key":"Return"}, False)
            except HTTPForbidden:
                pass
            else:
                raise AssertionError("Phone input accepted in Chrome sign-in")
            await tap(139)  # Menu
            for _ in range(core.handset.buttons.index("returnSpotify")):
                await tap(108, .15)  # Down
            await tap(353)  # OK
            await asyncio.wait_for(returned.wait(), 12)
            assert clients.active == "spotify" and not clients.signing_in and clients.navigation
            print("Isolated sidebar → local approval → ordinary Chrome → managed player cookie passed")
            await check_parked_layout(tv, core)
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await runner.cleanup()


async def check_parked_layout(tv, core):
    """Home must not tile with Chrome, even during kiosk startup."""
    pid = core.media.apps.process.pid

    def query(command):
        return json.loads(subprocess.check_output(["hyprctl", "-j", command], env=tv.env))

    monitor, = query("monitors")
    size = [monitor["width"], monitor["height"]]

    def home():
        layers = query("layers")[monitor["name"]]["levels"]["3"]
        return any(w["namespace"] == "visus-home" and [w["w"], w["h"]] == size for w in layers)

    def full_player():
        mapped = [w for w in query("clients") if w["mapped"]]
        return len(mapped) == 1 and mapped[0]["pid"] == pid and mapped[0]["size"] == size

    for delay in (0, 1):
        await asyncio.sleep(delay)
        await core.handle("app.home", {}, True)
        await tv.wait_for(home)
        await tv.wait_for(full_player)
        assert core.media.spotify_pid == pid
        # The offline player has no media session: Up and OK on the
        # widget must reopen the parked process, not send keys to Chrome.
        await tv.keys("Up", "Return")
        await tv.wait_for(lambda: not home() and query("activewindow").get("pid") == pid)
        assert full_player()
    print("Spotify and Home retained full geometry and restored focus")
    import apps
    def music(prop):
        return subprocess.run(["playerctl", "-p", f"chromium.instance{pid}", prop],
                              env=tv.env, capture_output=True, timeout=3, text=True).stdout.strip()

    await tv.keys("F8")
    await tv.wait_for(lambda: music("status") == "Playing")
    await tv.wait_for(lambda: float(music("position") or 0) > .4)
    with patch.dict(apps.CLIENTS, youtube=("YouTube", apps.CLIENTS["spotify"][1])):
        await core.handle("app.home", {}, True)
        await tv.wait_for(home)
        await core.handle("app.launch", {"id": "youtube"}, True)
        other = core.media.apps.process.pid
        await tv.wait_for(lambda: query("activewindow").get("pid") == other)
        await asyncio.sleep(.5)
        pair = {w["pid"]: w for w in query("clients") if w["mapped"]}
        assert pair[pid]["workspace"]["name"] == "visus-music"
        assert pair[other]["workspace"]["name"] != "visus-music"
        assert pair[other]["size"] == size
        assert music("status") == "Paused"
        position = float(music("position"))
        assert position > .4
        # A foreground command must never fall through to parked music.
        with patch("server.run", return_value="Volume: 0.40"):
            state = await core.handle("remote.state", {}, False)
        try:
            await core.handle("remote.media", {"command": "playpause", "mediaView": state["mediaView"]}, False)
        except PlaybackError as error:
            assert "unavailable" in str(error)  # This new page may not have a media session.
        assert music("status") == "Paused"
        assert abs(float(music("position")) - position) < .1
        # Simulate another MPRIS client asking the hidden player to play.
        subprocess.run(["playerctl", "-p", f"chromium.instance{pid}", "play"], env=tv.env, check=True)
        await asyncio.sleep(.4)
        await tv.wait_for(lambda: music("status") == "Paused")
        position = float(music("position"))
        await core.handle("app.home", {}, True)
        await tv.wait_for(home)
        await tv.wait_for(full_player)
        await core.handle("app.launch", {"id": "spotify"}, True)
        await tv.wait_for(lambda: not home() and query("activewindow").get("pid") == pid)
        assert full_player()
        assert music("status") == "Paused"
        assert abs(float(music("position")) - position) < .1
        print("Isolated Spotify → second Chrome → Home → same player, paused position and focus passed")

    # Already paused: mpv must not toggle the original session. Let the
    # short local fixture finish by itself rather than pressing Home.
    await core.handle("media.play", {"folder": "Music", "file": "test.wav"}, True)
    movie = core.media.player
    await tv.wait_for(lambda: query("activewindow").get("pid") == movie.pid)
    assert music("status") == "Paused"
    assert await asyncio.wait_for(movie.wait(), 8) == 0
    await tv.wait_for(home)
    await tv.wait_for(full_player)
    assert core.media.spotify_pid == pid and music("status") == "Paused"
    assert abs(float(music("position")) - position) < .1
    print("Local mpv natural exit restored paused Spotify without resuming")


async def browser(tv):
    runtime = tv.root / "visus"
    runtime.mkdir()

    def script(name, command):
        path = tv.root / name
        path.write_text("#!/bin/sh\n" + command + "\n")
        path.chmod(0o700)

    client = shlex.join([sys.executable, "-B", str(CORE / "client.py")]) + ' "$@"'
    script("visusctl", 'if [ "$1" = app.status ]; then ' + client +
           ' && touch "$HOME/apps-loaded"; exit $?; fi\nexec ' + client)
    script("visus-browser-input", "exec " + shlex.join(
        [sys.executable, "-I", "-B", str(CORE.parent / "browser_input.py")]) + ' "$@"')
    script("visus-wake-key", "exec " + shlex.join(
        ["env", "VISUS_SHELL=" + str(DASHBOARD / "shell.qml"), "bash", "-eu", str(DASHBOARD.parent / "wake-key.sh")]) + ' "$@"')
    if HYPRLAND:
        await start_hyprland(tv, script)
        if RETURN:
            mpv = shutil.which("mpv")
            assert mpv
            script("mpv", f'exec {shlex.quote(mpv)} --ao=null --vo=wlshm --length=3 "$@"')
    else:
        sway_bindings(tv, script)

    page = tv.root / "dummy.html"
    page.write_text("""<title>start</title><form><input id="first" autofocus>
<input id="second" type="password"><button type="button" onclick="location.href='next.html'">Next</button></form>
<script>
document.querySelector("form").onsubmit = e => { e.preventDefault(); document.title="unexpected-submit"; };
document.addEventListener("focusin", e => document.title=e.target.id || "button");
setTimeout(() => {document.getElementById("first").focus(); document.title=document.activeElement.id}, 300);
document.oninput = e => document.title=e.target.value==="q" ? "inserted" : "unexpected-input";
</script>""")
    # Empty offline provider step. A plain Return would implicitly submit.
    (tv.root / "next.html").write_text("""<title>next-page</title>
<form onsubmit="event.preventDefault();document.title='unexpected-submit'">
<input autofocus oninput="document.title=this.value==='q'?'typed':'unexpected-input'">
<button>Next</button></form>""")

    # A second local tab allows scrolling and a pointer-only control
    # without loading an external website or changing the real start page.
    sample = tv.root / "sample.html"
    sample.write_text("""<title>top</title><body style="height:300vh">
<div style="position:fixed;inset:0" onclick="document.title='clicked'">Pointer target</div>
<script>onscroll = () => document.title = scrollY > 0 ? 'scrolled' : 'top'</script>""")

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
if os.path.exists(os.path.join(os.environ["HOME"], "fixture-origin")):
    origin = open(os.path.join(os.environ["HOME"], "fixture-origin")).read()
    if args[-1] == "https://accounts.spotify.com/en/login?continue=https%3A%2F%2Fopen.spotify.com%2F":
        assert "--remote-debugging-pipe" not in args
        args[-1] = origin + "/signin"
    elif args[-1] != "--app=" + origin + "/":
        sys.exit(1)
elif {YOUTUBE!r} and args[-1] == "--app=https://www.youtube.com/tv":
    args[-1] = "--app=" + {(tv.root / "youtube.html").as_uri()!r}
elif args[-1] in ("https://accounts.spotify.com/en/login?continue=https%3A%2F%2Fopen.spotify.com%2F", "https://www.primevideo.com/"):
    args[-1] = {page.as_uri()!r}
elif args[-1] == {(CORE / "browser.html").as_uri()!r}:
    args.insert(-1, {sample.as_uri()!r})
else:
    sys.exit(1)
if {RETURN!r}:
    assert os.environ["DBUS_SESSION_BUS_ADDRESS"] == {tv.env["DBUS_SESSION_BUS_ADDRESS"]!r}
    os.environ["PULSE_SERVER"] = "unix:" + {str(tv.root / "no-audio")!r}
else:
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + {str(tv.root / "no-bus")!r}
slow = os.path.join(os.environ["HOME"], "slow-start")
if os.path.exists(slow):
    import time
    os.unlink(slow)
    time.sleep(2.5)
os.execv({chrome!r}, [{chrome!r}, "--disable-background-networking",
                       "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", *args])
""")
        wrapper.chmod(0o700)
        apps = core.media.apps

        async def keys(*buttons):
            await tv.keys(*buttons)
            await asyncio.sleep(.45)
        try:
            marker = apps.chrome / "spotify" / "fixture"
            marker.parent.mkdir(parents=True)
            marker.write_text("unchanged")
            tv.start("qs", "--path", str(DASHBOARD / "shell.qml"))
            await tv.wait_for(lambda: bool(core.subscribers))
            if YOUTUBE:
                await youtube_relaunch(tv, core)
                return
            if RETURN:
                await spotify_return(tv, core)
                return
            if HYPRLAND:
                await signin_back(tv, core, marker)
                return
            if sys.argv[1:] == ["--first-input"]:
                await first_input(tv, core, keys, title, marker)
                return
            # Model the attached receiver before both launches. Sway drops
            # keyboard focus if the last virtual keyboard disappears.
            seat = tv.start("wtype", "-s", "120000")
            await asyncio.sleep(.3)
            (tv.root / "fail-first-enable").touch()
            await core.handle("app.spotifySignIn", {}, True)
            await tv.wait_for(lambda: title("first"))
            await tv.wait_for(lambda: (tv.root / "keys-ready").exists())
            await keys("Down")
            assert title("second"), "forward focus"
            await keys("Up")
            assert title("first"), "reverse focus"
            await keys("Down")
            (tv.root / "fail-first-disable").touch()
            await keys("Right")
            assert core.handset.buttons == ["field"]
            assert not (tv.root / "fail-first-disable").exists()
            assert not (tv.root / "fail-first-enable").exists()
            await tv.wait_for(lambda: not (tv.root / "fail-first-disable.pending").exists())
            await keys("Return", "XF86Back")
            assert title("second") and not core.overlays.current, "cancel"
            await keys("Right")
            await keys("Return", "Down", "Down", "Down", *(["Right"] * 5), "Return")
            assert title("inserted"), "masked dummy insertion"
            await keys("Down")
            assert title("button"), "focus button"
            await keys("XF86Select")
            assert title("next-page"), "explicit activation"
            await keys("Right")
            assert not title("unexpected-submit"), "Right submitted the provider form"
            assert core.overlays.current and core.handset.buttons == ["field"]
            await tv.wait_for(lambda: keyboard_visible(tv))
            old_id = core.handset.menu_id
            await keys("XF86Select")
            await keys("XF86Back")
            assert title("next-page") and not core.overlays.current, "Back must discard"
            await keys("Right")
            await tv.wait_for(lambda: keyboard_visible(tv))
            core.emit("signin-ok", private=True, id=old_id)
            await keys("XF86Select")
            await keys("Down", "Down", "Down", *(["Right"] * 5))
            await keys("XF86Select")
            await tv.wait_for(lambda: title("typed") and not core.overlays.current)
            print("Spotify provider keyboard: consumer OK, cancel, reopen and no implicit submit passed")
            await keys("Left")
            assert title("first") or title("button"), "history back"
            await keys("XF86Back")
            await tv.wait_for(lambda: not apps.active)
            assert not core.media.spotify_pid and (apps.chrome / "spotify").is_dir()
            print("Chrome focus recovery, cancel, masked insertion, consumer OK, history and Back exit passed")
            # Keep the seat attached across Home and Settings. Each tap uses
            # another short-lived virtual keyboard. Removing the last one
            # before launch used to hide a crash on Chrome's first focus.
            await asyncio.sleep(.6)
            core.remote_enabled = True
            core.emit("snapshot", private=True, remoteEnabled=True)
            core.emit("navigate", private=True, page="settings")
            await asyncio.sleep(.4)
            await keys("Down", "Right", "Return")
            await keys(*(["Down"] * 6), "Return", "Right")
            (tv.root / "keys-ready").unlink(missing_ok=True)
            await keys("F12")
            await tv.wait_for(lambda: title("first"))
            await tv.wait_for(lambda: (tv.root / "keys-ready").exists())
            await asyncio.sleep(.5)
            assert seat.poll() is None and apps.signing_in and apps.active == "spotify", (
                "Spotify sign-in exited after focus", apps.process and apps.process.returncode)
            await keys("Down")
            assert title("second")
            await keys("Right")
            await tv.wait_for(lambda: keyboard_visible(tv))
            await keys("XF86Back")
            assert title("second") and not core.overlays.current
            await keys("Home")
            await tv.wait_for(lambda: not apps.active)
            assert not core.media.spotify_pid and marker.read_text() == "unchanged"
            seat.terminate()
            seat.wait(timeout=3)
            await asyncio.sleep(.6)
            print("Settings → Spotify sign-in with existing seat, keyboard, Home and profile marker passed")
            await core.handle("app.chromeSignIn", {"id": "prime"}, True)
            await tv.wait_for(lambda: title("first"))
            seat = tv.start("wtype", "-s", "120000")
            await asyncio.sleep(.5)
            await keys("Down")
            assert title("second") and apps.active == "prime"
            await keys("Right")
            await keys("Return", "Down", "Down", "Down", *(["Right"] * 5), "Return")
            assert title("inserted"), "Prime Video profile masked dummy insertion"
            await keys("Right")
            assert core.overlays.current and core.handset.buttons == ["field"]
            await keys("Home")
            await tv.wait_for(lambda: not apps.active)
            assert not core.overlays.current and not apps.full_browser
            seat.terminate()
            seat.wait(timeout=3)
            await asyncio.sleep(.6)
            print("Prime Video sign-in profile, focus, masked dummy insertion and exit passed")
            # Launch through the actual Apps grid.
            await keys("Right", "Right", "Return")
            await keys("Down", "Right", "Right", "Right")
            await keys("Return")
            await tv.wait_for(lambda: title("Visus Browser") or title("top"))
            await asyncio.sleep(.7)
            assert apps.active == "browser" and not apps.signing_in
            assert not (apps.chrome / "browser" / "fixture").exists()
            tv.start("wtype", "-s", "120000")

            async def menu(index):
                await keys("Menu")
                await tv.wait_for(lambda: bool(core.overlays.current and core.overlays.current["focus"]))
                assert core.handset.buttons[:4] == ["address", "pointer", "scrollDown", "scrollUp"]
                await keys(*(["Down"] * index), "Return")

            def seat_command(command):
                subprocess.run(["swaymsg", command], env=tv.env, check=True, stdout=subprocess.DEVNULL)

            if title("Visus Browser"):
                await menu(7)
            await tv.wait_for(lambda: title("top"))
            await menu(2)
            await tv.wait_for(lambda: title("scrolled"))
            await menu(3)
            await tv.wait_for(lambda: title("top"))
            seat_command("bindsym --whole-window button1 nop")
            pointer, move_pointer, click = await attach_pointer(tv)
            try:
                move_pointer(900, 600)
                await asyncio.sleep(.2)
                click()
                await asyncio.sleep(.25)
                assert title("top"), "D-pad mode leaked pointer input"
                await menu(1)
                assert (tv.root / "pointer").exists()
                move_pointer(920, 600)
                await asyncio.sleep(.2)
                click()
                await tv.wait_for(lambda: title("clicked"))
                await menu(1)
                assert not (tv.root / "pointer").exists()
            finally:
                pointer.close()
                await pointer.wait_closed()
            await menu(7)
            await tv.wait_for(lambda: title("Visus Browser"))
            print("Browser menu, next tab, page scrolling and pointer fallback passed")
            await menu(0)
            await tv.wait_for(lambda: core.handset.buttons == ["address"])
            await keys("Return", "Escape")
            assert title("Visus Browser") and not core.overlays.current, "address cancel"

            async def type_address(labels):
                await menu(0)
                await tv.wait_for(lambda: core.handset.buttons == ["address"])
                layout = list("1234567890qwertzuiopasdfghjklyxcvbnm./:-") + [
                    "#+=", "Space", "Shift", "Erase", "Clear", "Done", "https://", "www.", ".com", ".at"]
                path = []
                y, x = divmod(layout.index("q"), 10)
                for label in [*labels, "Done"]:
                    row, col = divmod(layout.index(label), 10)
                    path += ["Right" if col > x else "Left"] * abs(col - x)
                    path += ["Down" if row > y else "Up"] * abs(row - y)
                    path.append("Return")
                    y, x = row, col
                await keys(*path)

            # Compare only synthetic address drafts in a temporary stub.
            # Never submit the sample domain or the search to Chrome.
            helper = tv.root / "visus-browser-input"
            original = helper.read_text()
            for labels, expected in [
                (["https://", "https://", "www.", "i", ".com", "/"], "https://www.i.com/"),
                ([".at", "Clear", "q", "Space", "w"], "q w"),
            ]:
                script("visus-browser-input",
                       f'test "$1" = address && test "$(cat)" = {shlex.quote(expected)} && touch "$HOME/matched"')
                await type_address(labels)
                await tv.wait_for(lambda: (tv.root / "matched").exists())
                (tv.root / "matched").unlink()
            helper.write_text(original)
            print("Address shortcuts, repeated scheme and search spacing passed")

            await type_address("about:blank")
            assert title("Visus Browser"), "address submitted before OK"
            await keys("Return")
            await tv.wait_for(lambda: title("about:blank"))
            await keys("XF86HomePage")
            await tv.wait_for(lambda: not apps.active)
            print("Apps launcher, Chrome address review, explicit OK and Home passed")
        finally:
            await core.media.home()
            await runner.cleanup()


run(browser, replies=None, kwin=HYPRLAND)
