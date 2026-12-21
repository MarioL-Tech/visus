"""Real Jellyfin Desktop/Web in a disposable, loopback-only Wayland session."""
import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import urllib.request

from aiohttp import ClientError, ClientSession
from visus_wayland import DASHBOARD, run

sys.path.insert(0, str(DASHBOARD.parent / "core"))
from apps import Apps

URL = "http://127.0.0.1:8096"


async def library(tv):
    root = tv.root
    tv.env["DOTNET_PROCESSOR_COUNT"] = "4"
    server = tv.start("jellyfin", "--datadir", str(root / "data"), "--cachedir", str(root / "cache"),
                      "--configdir", str(root / "cfg"), "--logdir", str(root / "logs"))
    auth = 'MediaBrowser Client="Test", Device="Test", DeviceId="localtest", Version="1.0"'

    def api(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", "Authorization": auth}
        with urllib.request.urlopen(urllib.request.Request(URL + path, data, headers), timeout=10) as r:
            return json.loads(r.read() or "null")

    for _ in range(450):
        assert server.poll() is None, "Jellyfin server exited"
        try:
            if "Version" in api("/System/Info/Public"):
                break
        except OSError:
            pass
        await asyncio.sleep(.2)
    else:
        raise AssertionError("Server startup timed out")

    password = secrets.token_hex(12)
    api("/Startup/User")
    api("/Startup/User", {"Name": "Fixture", "Password": password})
    api("/Startup/Complete", {})
    user = api("/Users/AuthenticateByName", {"Username": "Fixture", "Pw": password})
    auth += ', Token="' + user["AccessToken"] + '"'
    subtitle = root / "test.srt"
    subtitle.write_text("1\n00:00:01,000 --> 00:00:12,000\nVISUS SUBTITLE TEST\n")
    for folder in ("Movies", "Shows"):
        path = root / folder
        path.mkdir()
        for title, color in (("Amber", "orange"), ("Ocean", "0x2050bf")):
            movie = path / (title + ".mkv")
            if folder == "Shows":
                os.link(root / "Movies" / movie.name, movie)
                continue
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s=1920x1080:r=12",
                "-i", str(subtitle), "-c:s", "srt", "-disposition:s:0", "default+forced",
                "-metadata:s:s:0", "language=eng", "-t", "30", "-c:v", "libx264",
                "-preset", "ultrafast", "-threads", "2", str(movie),
            ], check=True)
        api(f"/Library/VirtualFolders?name={folder}&collectionType=movies&refreshLibrary=false",
            {"LibraryOptions": {"PathInfos": [{"Path": str(path)}], "EnableRealtimeMonitor": False}})
    api("/Library/Refresh", {})
    for _ in range(150):
        if api("/Items?Recursive=true&IncludeItemTypes=Movie")["TotalRecordCount"] == 4:
            return password
        await asyncio.sleep(.4)
    raise AssertionError("Movie scan timed out")


# Observe the real Web client. Navigation uses Wayland keys, never DOM clicks.
STATE = """(() => {
    const a = document.activeElement;
    return {
        layout: localStorage.layout,
        seeded: localStorage.visusTest === 'seeded',
        tv: document.documentElement.classList.contains('layout-tv') && !!window.NativeShell,
        route: location.hash.split('?')[0],
        login: !!document.querySelector('input[type=password]:not([disabled])') &&
               a.matches('input:not([type=password])'),
        card: a.matches('.card') ? a.innerText.trim() : '',
        play: a.matches('.btnPlay'),
        selected: a.hasAttribute('data-visus-selected'),
        document: performance.timeOrigin
    };
})()"""


async def evaluate(client, expression):
    async with client.get("http://127.0.0.1:9696/json") as response:
        pages = await response.json()
    for page in pages:
        if page["url"].startswith(URL + "/web/"):
            async with client.ws_connect(page["webSocketDebuggerUrl"]) as ws:
                await ws.send_json(dict(id=1, method="Runtime.evaluate",
                                        params=dict(expression=expression, returnByValue=True)))
                async for message in ws:
                    result = message.json()
                    if result.get("id") == 1:
                        return result["result"]["result"].get("value")


async def expect(client, **wanted):
    state = None
    async with asyncio.timeout(25):
        for _ in range(100):
            try:
                state = await evaluate(client, STATE)
                if state and wanted.items() <= state.items():
                    return state
            except ClientError:  # Renderer switching or starting up.
                pass
            await asyncio.sleep(.2)
    raise AssertionError((wanted, state))


async def picture(visible):
    # The generated film is solid blue. Check the middle and the caption
    # band, not just the server clock. Reject controls and loading screens.
    for _ in range(44):
        frame = subprocess.check_output(["grim", "-s", "0.5", "-t", "ppm", "-"])
        _, size, _, pixels = frame.split(b"\n", 3)
        assert size == b"960 540"
        step = 960 * 3
        center = pixels[240 * step:300 * step]
        band = pixels[480 * step:520 * step]
        white = sum(min(pixel) > 220 for pixel in zip(band[::3], band[1::3], band[2::3]))
        rgb = tuple(sum(center[i::3]) // (len(center) // 3) for i in range(3))
        blue = all(abs(a - b) < 10 for a, b in zip(rgb, (32, 80, 191)))
        if blue and (white > 500 if visible else white == 0):
            print("Ocean RGB:", rgb, "caption pixels:", white)
            return
        await asyncio.sleep(.35)
    raise AssertionError(("Expected blue picture, subtitle visible:", visible, rgb, white))


async def check(tv):
    os.environ.clear()
    os.environ.update(tv.env)
    password = await library(tv)
    os.environ.pop("QT_QUICK_BACKEND")
    os.environ.update(QTWEBENGINE_REMOTE_DEBUGGING="127.0.0.1:9696", LIBGL_ALWAYS_SOFTWARE="1",
                      QSG_RHI_BACKEND="opengl", LP_NUM_THREADS="1",
                      VK_DRIVER_FILES="/dev/null", LIBVA_DRIVER_NAME="none")
    apps = Apps()
    await apps.handle("app.server", {"url": URL})
    conf, data = apps._settings()
    data["sections"]["video"] = {"hardwareDecoding": "disabled"}
    conf.write_text(json.dumps(data))
    async with ClientSession() as client:
        try:
            await apps.handle("app.launch", {"id": "jellyfin"})
            await expect(client, login=True, tv=True, layout="tv")
            subprocess.run(["wtype", "-s", "180", "Fixture", "-s", "250", "-k", "Tab",
                            "-s", "250", password, "-s", "120", "-k", "Return"], check=True)
            await expect(client, route="#/home", card="Movies")
            await evaluate(client, "localStorage.layout='desktop'; localStorage.visusTest='seeded'")
            await expect(client, layout="desktop", seeded=True)
            await asyncio.sleep(1)  # Allow Chromium's deferred storage write.

            for launch in range(2):
                await apps.handle("app.home", {})
                await apps.handle("app.launch", {"id": "jellyfin"})
                home = await expect(client, layout="tv", tv=True, seeded=True, route="#/home", card="Movies")
                doc = home["document"]

                async def move(key, route, **fields):
                    # The next page can focus a control while the transition
                    # still suppresses remote keys. Allow a normal viewing pause.
                    await asyncio.sleep(.8)
                    await tv.keys(key)
                    await expect(client, route="#/" + route, document=doc, **fields)

                await move("Right", "home", card="Shows", selected=True)
                await move("Left", "home", card="Movies", selected=True)
                await move("Return", "movies", card="Amber")
                await move("Right", "movies", card="Ocean", selected=True)
                await move("Return", "details", play=True)
                if not launch and "--video" in sys.argv:
                    await move("Return", "video")
                    await picture(True)
                    await picture(False)
                    await move("Escape", "details", play=True)
                await move("Escape", "movies", card="Ocean", selected=True)
                print("Passed:", "relaunch" if launch else "saved Desktop layout")
        finally:
            await apps.close()


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--video"]):
        sys.exit("Usage: visus-jellyfin.py [--video]")
    network = os.readlink("/proc/self/ns/net")
    if "VISUS_TEST_PARENT_NET" not in os.environ:
        os.environ["VISUS_TEST_PARENT_NET"] = network
        os.execvp("unshare", ["unshare", "--map-current-user", "--net", "--keep-caps",
                              sys.executable, "-B", *sys.argv])
    if os.environ["VISUS_TEST_PARENT_NET"] == network or [name for _, name in socket.if_nameindex()] != ["lo"]:
        sys.exit("Requires a private network namespace")
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    run(check, replies=None)
