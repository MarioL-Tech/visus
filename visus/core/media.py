"""Session-local playback and a closed set of Wayland input operations."""
import asyncio
import errno
from pathlib import Path
from shutil import which
import json
import os

from apps import Apps, require_client
import mpris

FORMATS = {
    "Videos": {".mkv", ".mp4", ".webm", ".mov", ".avi", ".m4v"},
    "Music": {".mp3", ".flac", ".ogg", ".m4a", ".wav", ".opus"},
}
KEYS = {"Up", "Down", "Left", "Right", "Return", "BackSpace", "Tab", "Escape"}
SINK = "@DEFAULT_AUDIO_SINK@"
VOLUME = {
    "up": ["set-volume", "-l", "1", SINK, "5%+"],
    "down": ["set-volume", SINK, "5%-"],
    "mute": ["set-mute", SINK, "toggle"],
}
PLAYBACK = {
    "playpause": ["cycle", "pause"],
    "forward": ["seek", 10, "relative+exact"],
    "rewind": ["seek", -10, "relative+exact"],
    "next": ["playlist-next", "weak"],
    "previous": ["playlist-prev", "weak"],
}


async def run(*args, payload=b"", locale="C"):
    proc = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, env={**os.environ, "LC_ALL": locale})
    try:
        out, _ = await asyncio.wait_for(proc.communicate(payload), 4)
    except (TimeoutError, asyncio.CancelledError):
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    if proc.returncode:
        raise RuntimeError("Command failed")
    return out.decode().strip()


async def input_event(name, data):
    if name == "key":
        key = data["key"]
        if key == "Back":
            key = "Escape"
        if key not in KEYS:
            raise ValueError()
        # Give the compositor time to attach each virtual keyboard.
        await run("wtype", "-s", "65", "-k", key, "-s", "20")
    elif name == "text":
        text = data["text"]
        if not isinstance(text, str) or not text.isprintable() or not 1 <= len(text) <= 1024:
            raise ValueError()
        # wtype decodes stdin using the process locale. In C it silently
        # drops the first non-ASCII character and everything after it.
        await run("wtype", "-s", "65", "-", payload=text.encode("utf-8"), locale="C.UTF-8")
    elif name == "pointer":
        if data.get("click") is True:
            await run("wlrctl", "pointer", "click")
        else:
            delta = [data["dx"], data["dy"]]
            if any(type(n) is not int or abs(n) > 4096 for n in delta):
                raise ValueError()
            await run("wlrctl", "pointer", "move", *map(str, delta))
    else:
        raise ValueError()


async def confirm_pause(watch, state=None):
    async with asyncio.timeout(3):
        if state is None:
            state = (await watch.states.readline()).strip()
        if state == b"Playing":
            await watch.send("pause", watch.live)
            state = (await watch.states.readline()).strip()
        if state != b"Paused" or not watch.live():
            raise RuntimeError("Spotify did not confirm pause")


async def pause_spotify(apps):
    """Keep the original connection and owner through handoff and re-pause."""
    watch = mpris.Player(apps)
    try:
        async with asyncio.timeout(3):
            if await watch.open(watch=True):
                await confirm_pause(watch)
                return watch
    except BaseException as error:
        await watch.close()
        if not isinstance(error, Exception):
            raise
        raise mpris.PlaybackError(watch.attempted) from None
    await watch.close()
    return None  # No local media session to retain.


async def move_spotify(pid, *, hide):
    # The dashboard is a layer. Two ordinary clients on its workspace
    # would tile or compete for fullscreen. Move only our exact window.
    destination = '"name:visus-music"' if hide else "hl.get_active_workspace().id"
    expected = 'w.workspace.name == "visus-music" and not w.workspace.visible' if hide else (
        "w.workspace.id == hl.get_active_workspace().id")
    command = f"""
        local w
        for _, candidate in ipairs(hl.get_windows({{mapped=true}})) do
            if candidate.pid == {pid} then
                if w then error("Multiple windows") end
                w = candidate
            end
        end
        if not w then error("Missing player") end
        hl.dispatch(hl.dsp.window.move({{window=w, workspace={destination}, follow=false}}))
        if not w.workspace or not ({expected}) then
            error("Player did not move")
        end
    """
    if await run("hyprctl", "eval", command) != "ok":
        raise RuntimeError("Cannot move Spotify")


def resolve_file(folder, name):
    suffixes = FORMATS[folder]
    if not isinstance(name, str) or Path(name).name != name or name.startswith("."):
        raise ValueError()
    file = Path.home() / folder / name
    if file.is_symlink() or file.parent.is_symlink() or not file.is_file() or file.suffix.lower() not in suffixes:
        raise ValueError()
    return file


class Media:
    def __init__(self, runtime):
        self.apps = Apps()
        self.held = None
        self.guard = None
        self.repause = None
        self.watch = None
        self.parked = False
        self.player = None
        self.title = ""
        self.socket = runtime / "mpv.sock"
        self.lock = asyncio.Lock()

    @property
    def active(self):
        if self.player and self.player.returncode is None:
            return "mpv"
        return "" if self.spotify_pid else self.apps.active

    @property
    def spotify_pid(self):
        if self.parked and self.apps.active == "spotify":
            return self.apps.process.pid
        return 0

    @property
    def control_target(self):
        """Local identity and role, never supplied by a remote client."""
        active = self.active
        if active == "mpv":
            return active, self.player
        if active or self.spotify_pid:
            return active or "parked", self.apps.process
        return None

    async def stop_player(self):
        if self.player and self.player.returncode is None:
            try:
                self.player.terminate()
                await asyncio.wait_for(self.player.wait(), 3)
            except TimeoutError:
                self.player.kill()
                await self.player.wait()
            except ProcessLookupError:
                pass
        self.player = None
        self.title = ""
        self.socket.unlink(missing_ok=True)

    async def close_signin_window(self):
        # SIGTERM can lose a newly issued Spotify cookie even on exit 0.
        # Match and close the focused sign-in window in one compositor call.
        # Never send a shortcut to whichever app happens to be focused.
        process = self.apps.process
        if not self.apps.signing_in or self.apps.active != "spotify":
            raise ValueError("No Spotify sign-in")
        command = ("local w = hl.get_active_window(); "
                   f"if w and w.pid == {process.pid} then hl.dispatch(hl.dsp.window.close()) "
                   "else error('Sign-in is not focused') end")
        if await run("hyprctl", "eval", command) != "ok":
            raise RuntimeError("Sign-in is not focused")
        await asyncio.wait_for(process.wait(), 4)
        self.apps.signin_event("window-closed")

    async def hold_music(self):
        """Under media.lock, separate paused Spotify from the foreground client."""
        if self.apps.active != "spotify" or self.apps.signing_in:
            return
        pid = self.apps.process.pid
        watch = await pause_spotify(self.apps)
        if not watch:
            await self.apps.close()
            self.parked = False
            return
        try:
            await move_spotify(pid, hide=True)
        except BaseException:
            await watch.close()
            raise
        self.held, self.apps = self.apps, Apps()
        self.watch = watch
        self.guard = asyncio.create_task(self.guard_music(self.held, watch))
        self.parked = False

    async def guard_music(self, held, watch):
        # Another controller can ask Chrome to play even when hidden.
        # Re-pause just that session; never send a global toggle.
        try:
            while held.active and (line := await watch.states.readline()):
                if line.strip() == b"Playing":
                    self.repause = asyncio.create_task(confirm_pause(watch, b"Playing"))
                    await self.repause
                    self.repause = None
        except Exception:
            # Including loss of the pinned D-Bus connection.
            pass
        async with self.lock:
            if self.held is held:
                # Do not keep an uncontrolled browser behind another player.
                await watch.close()
                await held.close()
                self.held = None
                self.watch = None
                self.guard = None
                self.repause = None

    async def stop_guard(self):
        self.guard.cancel()
        await asyncio.gather(self.guard, return_exceptions=True)
        # A failed launch can cancel the task before it ever starts.
        await self.watch.close()
        self.watch = None
        self.guard = None
        self.repause = None

    def music_watch_live(self):
        # A failed pause may already be settled while the guard waits for
        # media.lock. Don't wait here: restore_music still drains pending work.
        pause = self.repause
        if pause is not None and pause.done() and (pause.cancelled() or pause.exception() is not None):
            return False
        watch = self.watch
        return (watch is not None and not watch.states.at_eof()
                and watch.states.exception() is None and watch.live())

    async def restore_music(self):
        if not self.held:
            return
        await self.apps.close()
        # Home may race the guard's targeted pause after an external Play.
        # Await only that bounded operation, not the guard (it needs our lock).
        try:
            async with asyncio.timeout(3):
                # Let the reader consume already queued state changes,
                # including another Play immediately following Paused.
                await asyncio.sleep(0)
                while self.repause is not None:
                    await asyncio.shield(self.repause)
                    await asyncio.sleep(0)
                if not self.music_watch_live():
                    raise RuntimeError("Spotify watch closed")
        except (OSError, RuntimeError, TimeoutError):
            await self.held.close()
        await self.stop_guard()
        self.apps, self.held = self.held, None
        self.parked = True
        if self.apps.active:
            try:
                await move_spotify(self.apps.process.pid, hide=False)
            except (OSError, RuntimeError, TimeoutError):
                # Never leave an invisible player behind after a compositor error.
                await self.apps.close()

    async def launch(self, data):
        # Core has dismissed sharing under the media lock. Don't interrupt
        # playback for a missing client. A parked Spotify is still in apps;
        # a held one can be restored without starting a new process.
        app = data["id"]
        reuse_held = (app == "spotify" and self.held and self.held.active == app
                      and self.music_watch_live())
        if self.apps.active != app and not reuse_held:
            require_client(app)
        await self.stop_player()
        if app == "spotify":
            await self.restore_music()
        else:
            await self.hold_music()
        try:
            await self.apps.handle("launch", data)
        except BaseException:
            await self.restore_music()
            raise
        self.parked = False

    async def home(self, keep_music=False):
        await self.stop_player()
        if self.held:
            if keep_music:
                await self.restore_music()
                return
            await self.stop_guard()
            await self.held.close()
            self.held = None
        self.parked = keep_music and self.apps.active == "spotify" and not self.apps.signing_in
        if not self.parked:
            if self.apps.signing_in and self.apps.active == "spotify":
                try:
                    await self.close_signin_window()
                except (OSError, RuntimeError, TimeoutError, ValueError):
                    # Home and Back must still work if Chrome is hung.
                    self.apps.signin_event("window-close-fallback")
            await self.apps.close()

    async def play(self, data):
        file = resolve_file(data["folder"], data["file"])
        # Fail before interrupting playback. Spawn can still fail after handoff.
        if not which("mpv"):
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), "mpv")
        # Only local videos resume. Keep positions in the private Core
        # runtime directory, not in a persistent shared TV history.
        resume = ["--no-resume-playback"]
        if data["folder"] == "Videos":
            resume = ["--save-position-on-quit", "--resume-playback-check-mtime",
                      "--watch-later-options=start", "--watch-later-dir=" + str(self.socket.parent / "resume")]
        if self.apps.signing_in:
            await self.home()
        await self.hold_music()
        await self.stop_player()
        try:
            await self.apps.close()
            self.player = await asyncio.create_subprocess_exec(
                "mpv", "--no-config", "--fullscreen", "--force-window=yes", "--hwdec=auto-safe",
                "--input-conf=/etc/visus/mpv-input.conf", "--input-ipc-server=" + str(self.socket),
                *resume, "--", str(file), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL)
        except BaseException:
            await self.restore_music()
            raise
        self.title = file.name

    async def control(self, command, *, current):
        if command == "stop":
            await self.home()
            return
        target = self.control_target
        if not target or self.apps.full_browser:
            raise mpris.PlaybackError()
        if self.active != "mpv":
            await mpris.dispatch(self.apps, command, lambda: target == self.control_target and current())
            return
        attempted = False
        try:
            async with asyncio.timeout(2):
                reader, writer = await asyncio.open_unix_connection(self.socket)
                try:
                    if target != self.control_target or not current():
                        raise mpris.PlaybackError()
                    payload = json.dumps({"command": PLAYBACK[command], "request_id": 1})
                    attempted = True
                    writer.write(payload.encode() + b"\n")
                    await writer.drain()
                    while line := await reader.readline():
                        result = json.loads(line)
                        if result.get("request_id") == 1:
                            if result.get("error") != "success":
                                raise RuntimeError("Unsupported by player")
                            return
                    raise RuntimeError("Player closed")
                finally:
                    writer.close()
        except Exception:
            raise mpris.PlaybackError(attempted) from None
