"""Session-owned TV clients. Only launch fixed apps; never accept command lines."""

import asyncio
import json
import os
from pathlib import Path
import re
import select
import shutil
import sys
import tempfile
import time
from urllib.parse import urlsplit
from uuid import uuid4


CLIENTS = {
    "jellyfin": ("Jellyfin", None),
    "youtube": ("YouTube", "https://www.youtube.com/tv"),
    "netflix": ("Netflix", "https://www.netflix.com/"),
    "prime": ("Amazon Prime Video", "https://www.primevideo.com/"),
    "disney": ("Disney+", "https://www.disneyplus.com/"),
    "spotify": ("Spotify", "https://open.spotify.com/"),
    "joyn": ("Joyn", "https://www.joyn.at/"),
    "browser": ("Chrome Browser", None),
}


# Start at the official homepages so providers generate their own sign-in
# links and state. Never accept a redirect URL from the caller.
CHROME_SIGNIN = ("prime", "disney", "joyn")
SPOTIFY_LOGIN = "https://accounts.spotify.com/en/login?continue=https%3A%2F%2Fopen.spotify.com%2F"


def original_player(data):
    if "original" not in data:
        return False
    if data.get("id") != "spotify" or type(data["original"]) is not bool:
        raise ValueError("Invalid original player request")
    return data["original"]


def executable(app):
    return "jellyfin-desktop" if app == "jellyfin" else "google-chrome-stable"


class ClientNotInstalled(ValueError):
    """The executable for a supported client was absent at lookup."""


def require_client(app):
    program = executable(app)
    if not shutil.which(program):
        raise ClientNotInstalled("Client not installed")
    return program


def address(value):
    if value == "":
        return ""
    if isinstance(value, str) and len(value) <= 512 and re.fullmatch(
        r"https?://(?:[a-zA-Z0-9._-]+|\[[a-fA-F0-9:]+\])(?::[0-9]+)?(?:/[a-zA-Z0-9._~/-]*)?", value
    ):
        parsed = urlsplit(value)
        if parsed.hostname and parsed.port != 0 and ".." not in parsed.path.split("/"):
            return value
    raise ValueError("Enter an HTTP(S) server address without credentials or query parameters")


def read_json(path):
    if path.is_symlink():
        raise ValueError("Unexpected profile link")
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Invalid profile settings")
    return value


def save_json(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(json.dumps(value).encode())
            tmp.flush()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


async def install_navigation(process, url):
    """Install one fixed, isolated keyboard handler in the managed app tab.

    The private Chrome pipe is never exposed to the API or page. Don't enable
    network inspection, read page content, or forward browser messages.
    """
    sequence = 0

    async def read_message(marker):
        # Chrome interleaves events with replies. Discard unrelated events
        # (including console output) and skip oversized frames as a unit.
        while True:
            oversized = False
            while True:
                try:
                    frame = await process.stdout.readuntil(b"\0")
                    break
                except asyncio.LimitOverrunError as exc:
                    await process.stdout.readexactly(exc.consumed)
                    oversized = True
            if not oversized and marker in frame:
                return json.loads(frame[:-1])

    async def request(method, **params):
        nonlocal sequence
        sequence += 1
        message = {"id": sequence, "method": method, "params": params}
        if method.startswith(("Page.", "Runtime.")):
            message["sessionId"] = session
        process.stdin.write(json.dumps(message).encode() + b"\0")
        await process.stdin.drain()
        while True:
            response = await read_message(b'"id"')
            if response.get("id") == sequence:
                return response["result"]

    origin = url.removesuffix("/")
    spotify = url == CLIENTS["spotify"][1]
    async with asyncio.timeout(20):
        while True:
            targets = (await request("Target.getTargets"))["targetInfos"]
            page = next((t for t in targets if t["type"] == "page"
                         and t["url"].startswith(origin + "/")), None)
            if page:
                break
            await asyncio.sleep(.2)
        session = (await request("Target.attachToTarget", targetId=page["targetId"], flatten=True))["sessionId"]
        await request("Page.enable")
        consent = Path(__file__).with_name("consent.js").read_text()
        script = consent + "\n"
        if spotify or any(url == CLIENTS[name][1] for name in ("netflix", "prime", "disney", "joyn")):
            script += Path(__file__).with_name("login.js").read_text() + "\n"
        script += Path(__file__).with_name("navigation.js").read_text()
        if spotify:
            # Only the isolated TV world can request the local confirmation
            # screen. No page callback, sign-in authority, arguments or URL.
            await request("Runtime.enable")
            await request("Runtime.addBinding", name="visusLoginPrompt", executionContextName="VisusNavigation")
            script += "\n" + Path(__file__).with_name("spotify.js").read_text()
        source = f"if (location.origin === {json.dumps(origin)}) {{\n{script}\n}}"
        if spotify:
            # Separate sign-in handling on Spotify Accounts, never Google.
            login = Path(__file__).with_name("login.js").read_text()
            source += f' else if (location.origin === "https://accounts.spotify.com") {{\n{consent}\n{login}\n}}'
        await request("Page.addScriptToEvaluateOnNewDocument",
                      source=source,
                      worldName="VisusNavigation", runImmediately=True)
    # Never log or forward browser messages. Recognize one empty signal
    # from this managed session, not a command supplied by the page.
    if spotify:
        while True:
            event = await read_message(b'"Runtime.bindingCalled"')
            if event.get("sessionId") == session and event.get("method") == "Runtime.bindingCalled":
                params = event.get("params", {})
                if params.get("name") == "visusLoginPrompt" and params.get("payload") == "":
                    return "spotify-login-prompt"
    while await process.stdout.read(65536):
        pass


class Apps:
    def __init__(self):
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        self.chrome = data / "visus" / "chrome"
        # Reuse the pre-Phase-2 client's default profile, including its sign-in.
        self.jellyfin = data / "jellyfin-desktop"
        self.lock = asyncio.Lock()
        self.navigation = None
        self.process = None
        self.player_fd = None
        self.current = ""
        self._signin = False
        self._signin_helper = None
        self._signin_started = None
        self._first_control = False

    def signin_event(self, event):
        # Local journal only. Callers supply fixed lifecycle labels, never
        # input values, command arguments, window details or browser output.
        if self._signin_started is None:
            return
        if event == "first-control":
            if self._first_control or not self.active:
                return
            self._first_control = True
        elapsed = round((time.monotonic() - self._signin_started) * 1000)
        print(f"spotify-signin pid={self.process.pid} ms={elapsed} {event}", file=sys.stderr, flush=True)

    def report_signin_exit(self):
        if self._signin_started is not None and self.process.returncode is not None:
            code = self.process.returncode
            self.signin_event(f"signal={-code}" if code < 0 else f"exit={code}")
            self._signin_started = None

    @property
    def active(self):
        return self.current if self.process and self.process.returncode is None else ""

    @property
    def signing_in(self):
        return bool(self.active) and self._signin

    @property
    def full_browser(self):
        return self.signing_in or self.active == "browser"

    def _profile(self, app):
        if app != "jellyfin":
            return self.chrome / app
        profiles = self.jellyfin / "profiles"
        index = read_json(self.jellyfin / "profiles.json")
        default = index.get("defaultProfile")
        if profiles.is_symlink() or self.jellyfin.is_symlink():
            raise ValueError("Unexpected profile link")
        if default:
            if not isinstance(default, str) or not re.fullmatch("[0-9a-f]{32}", default):
                raise ValueError("Invalid default profile")
            if (profiles / default).is_dir():
                return profiles / default
        # Same fallback order as Jellyfin Desktop's src/main.cpp.
        return next((p for p in sorted(profiles.glob("*"))
                     if re.fullmatch("[0-9a-f]{32}", p.name) and p.is_dir()), None)

    def _settings(self):
        profile = self._profile("jellyfin")
        if not profile:
            return None, {}
        if profile.is_symlink():
            raise ValueError("Unexpected profile link")
        path = profile / "jellyfin-desktop.conf"
        settings = read_json(path)
        if path.exists() and settings.get("version") != 7:
            raise ValueError("Open Jellyfin to migrate its settings first")
        sections = settings.get("sections", {})
        if not isinstance(sections, dict) or not isinstance(sections.get("main", {}), dict):
            raise ValueError("Invalid Jellyfin settings")
        return path, settings

    def _set_server(self, url):
        path, settings = self._settings()
        if path is None:
            profile = self.jellyfin / "profiles" / uuid4().hex
            save_json(profile / "profile.json", {"name": "Default"})
            index = read_json(self.jellyfin / "profiles.json")
            index["defaultProfile"] = profile.name
            save_json(self.jellyfin / "profiles.json", index)
            path = profile / "jellyfin-desktop.conf"
        settings["version"] = 7
        settings.setdefault("sections", {}).setdefault("main", {})["userWebClient"] = url
        save_json(path, settings)

    def _reset(self, app):
        profile = self._profile(app)
        if not profile or profile.is_symlink() or not profile.is_dir():
            raise ValueError("No local profile to reset")
        if app == "jellyfin":
            # Keep the profile ID and other local users intact. Authentication
            # lives in storage.json and QtWebEngine below the profile directory.
            _, settings = self._settings()
            server = address(settings.get("sections", {}).get("main", {}).get("userWebClient", ""))
            meta = read_json(profile / "profile.json")
        archive = profile.parent / "visus-archives"
        if archive.is_symlink():
            raise ValueError("Unexpected archive link")
        archive.mkdir(mode=0o700, exist_ok=True)
        backup = archive / (profile.name + "-" + uuid4().hex)
        if app != "jellyfin":
            profile.rename(backup)
            return
        # Prepare before moving the old directory, so an out-of-space error
        # cannot accidentally make another household profile the default.
        with tempfile.TemporaryDirectory(dir=archive) as tmp:
            fresh = Path(tmp) / "fresh"
            save_json(fresh / "profile.json", {"name": meta.get("name", "Default")})
            save_json(fresh / "jellyfin-desktop.conf", {
                "version": 7, "sections": {"main": {"userWebClient": server}},
            })
            profile.rename(backup)
            try:
                fresh.rename(profile)
            except OSError:
                backup.rename(profile)
                raise

    def _status(self):
        try:
            path, settings = self._settings()
            server = address(settings.get("sections", {}).get("main", {}).get("userWebClient", ""))
            jellyfin = path is not None
        except (ValueError, OSError):
            # Don't leak an unsupported URL or let one broken profile block Home.
            server, jellyfin = None, False
        return {
            "active": self.active,
            "server": server,
            "localInstalled": bool(shutil.which("mpv")),
            "apps": [
                {"id": app, "name": name, "installed": bool(shutil.which(executable(app))),
                 "profile": jellyfin if app == "jellyfin" else self._profile(app).is_dir()}
                for app, (name, _) in CLIENTS.items()
            ],
        }

    async def release_signin_keyboard(self):
        helper = self._signin_helper
        if helper is None:
            return
        if helper.returncode is None:
            try:
                helper.terminate()
            except ProcessLookupError:
                pass
        await helper.wait()
        self._signin_helper = None
        self.signin_event("helper-released")

    def player_alive(self):
        # Pin the child itself, not just its recyclable numeric PID. A
        # launcher which exits and delegates playback cannot be verified.
        if self.player_fd is None or self.process is not self.player_fd[0]:
            return False
        poll = select.poll()
        poll.register(self.player_fd[1], select.POLLIN)
        return not poll.poll(0)

    async def _stop(self):
        await self.release_signin_keyboard()
        if self.active:
            try:
                self.signin_event("stop-requested")
                self.process.terminate()
                try:
                    await asyncio.wait_for(self.process.wait(), 5)
                except TimeoutError:
                    self.process.kill()
                    await self.process.wait()
            except ProcessLookupError:
                await self.process.wait()
        self.report_signin_exit()
        if self.navigation:
            self.navigation.cancel()
            await asyncio.gather(self.navigation, return_exceptions=True)
            self.navigation = None
        if self.player_fd is not None:
            os.close(self.player_fd[1])
            self.player_fd = None
        self.process = None
        self.current = ""
        self._signin = False

    async def _launch(self, app, original=False, *, signin=False):
        if self.active == app:
            if original or signin or self.signing_in:
                raise ValueError("Stop Spotify first")
            return
        # Recheck after any asynchronous player handoff.
        command = [require_client(app)]
        streams = asyncio.subprocess.DEVNULL
        if app == "jellyfin":
            command.extend(["--tv", "--fullscreen"])
        else:
            profile = self._profile(app)
            profile.mkdir(mode=0o700, parents=True, exist_ok=True)
            if profile.is_symlink():
                raise ValueError("Unexpected profile link")
            # /tv redirects desktop browsers to the mouse-oriented site.
            # Only YouTube's isolated Chrome process should advertise a TV.
            if app == "youtube":
                command.append("--user-agent=Mozilla/5.0 (SMART-TV; Linux x86_64) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36")
            elif not original and not signin and app != "browser":
                streams = asyncio.subprocess.PIPE
                command = [sys.executable, str(Path(__file__).with_name("chrome.py"))]
            command.extend(["--ozone-platform=wayland", "--user-data-dir=" + str(profile),
                            "--no-first-run", "--no-default-browser-check"])
            if app == "browser":
                command.append(Path(__file__).with_name("browser.html").resolve().as_uri())
            elif signin:
                # The user checks the address bar and operates Chrome directly.
                # Never attach DevTools, read redirects or transfer cookies.
                command.append(SPOTIFY_LOGIN if app == "spotify" else CLIENTS[app][1])
            else:
                command.extend(["--enable-features=AcceleratedVideoDecodeLinuxGL",
                                "--hide-crash-restore-bubble", "--kiosk", "--app=" + CLIENTS[app][1]])
        await self._stop()
        if signin and app == "spotify":
            # The last remote tap can leave a Wayland seat with keyboards
            # but no active keymap. Chrome 150 can crash at first focus if
            # modifiers arrive before the keymap. Select a temporary map
            # with a modifier update, cleared before launch (no keys/text).
            self._signin_helper = await asyncio.create_subprocess_exec(
                "wtype", "-M", "shift", "-m", "shift", "-s", "10000",
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.sleep(.15)
                if self._signin_helper.returncode is not None:
                    raise ValueError("Could not prepare sign-in keyboard")
                await self._start(app, command, streams, signin, startup=2)
                # Core must hide the fullscreen dashboard before Chrome can
                # take focus. Keep the helper until that handoff completes.
            except BaseException:
                self.report_signin_exit()
                await self.release_signin_keyboard()
                raise
        else:
            await self._start(app, command, streams, signin)

    async def _start(self, app, command, streams, signin, startup=0.25):
        self.process = await asyncio.create_subprocess_exec(
            *command, stdin=streams, stdout=streams,
            stderr=asyncio.subprocess.DEVNULL, umask=0o077,
        )
        self.current = app
        self._signin = signin
        if not signin and app != "browser" and hasattr(os, "pidfd_open"):
            try:
                self.player_fd = self.process, os.pidfd_open(self.process.pid)
            except OSError:
                pass  # Navigation and Stop do not need a media session.
        if signin and app == "spotify":
            self._signin_started = time.monotonic()
            self._first_control = False
            self.signin_event("started")
        if streams == asyncio.subprocess.PIPE:
            self.navigation = asyncio.create_task(install_navigation(self.process, CLIENTS[app][1]))
        try:
            await asyncio.wait_for(self.process.wait(), startup)
        except TimeoutError:
            return
        raise ValueError("Client exited during startup")

    async def handle(self, action: str, data: dict) -> dict:
        async with self.lock:
            action = action.removeprefix("app.")
            app = data.get("id")
            if action in ("launch", "reset") and (not isinstance(app, str) or app not in CLIENTS):
                raise ValueError("Unknown TV application")
            if action == "launch" and app == "browser" and set(data) != {"id"}:
                raise ValueError("Unexpected browser arguments")
            if action == "launch":
                await self._launch(app, original_player(data))
            elif action in ("spotifySignIn", "chromeSignIn"):
                if action == "spotifySignIn" and not data:
                    app = "spotify"
                elif action != "chromeSignIn" or set(data) != {"id"} or app not in CHROME_SIGNIN:
                    raise ValueError("Invalid sign-in request")
                if self.active:
                    raise ValueError("Close the current app before signing in")
                await self._launch(app, signin=True)
            elif action == "home":
                await self._stop()
            elif action == "server":
                if self.active == "jellyfin":
                    raise ValueError("Close Jellyfin first")
                self._set_server(address(data.get("url")))
            elif action == "reset":
                if self.active == app or data.get("confirm") is not True:
                    raise ValueError("Close the app and confirm the profile reset")
                self._reset(app)
            elif action != "status":
                raise ValueError("Unknown application action")
            return self._status()

    async def close(self):
        async with self.lock:
            await self._stop()
