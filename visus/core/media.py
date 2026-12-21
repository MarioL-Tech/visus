"""Session-local playback and a closed set of Wayland input operations."""
import asyncio
from pathlib import Path
import json
import os

from apps import Apps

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
    "playpause": (["cycle", "pause"], ["play-pause"], "space"),
    "forward": (["seek", 10], ["position", "10+"], "Right"),
    "rewind": (["seek", -10], ["position", "10-"], "Left"),
    "next": (["playlist-next", "weak"], ["next"], "XF86AudioNext"),
    "previous": (["playlist-prev", "weak"], ["previous"], "XF86AudioPrev"),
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

    async def home(self, keep_music=False):
        await self.stop_player()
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
        await self.home()
        self.player = await asyncio.create_subprocess_exec(
            "mpv", "--no-config", "--fullscreen", "--force-window=yes", "--hwdec=auto-safe",
            "--input-conf=/etc/visus/mpv-input.conf", "--input-ipc-server=" + str(self.socket),
            "--", str(file), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL)
        self.title = file.name

    async def control(self, command):
        if command == "stop":
            await self.home()
            return
        ipc, mpris, fallback = PLAYBACK[command]
        if self.active == "mpv":
            async with asyncio.timeout(2):
                reader, writer = await asyncio.open_unix_connection(self.socket)
                try:
                    writer.write(json.dumps({"command": ipc, "request_id": 1}).encode() + b"\n")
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
        elif self.apps.active == "spotify":
            # Never send synthetic keys to the dashboard or another player.
            await run("playerctl", "-p", f"chromium.instance{self.apps.process.pid}", *mpris)
        elif self.active:
            try:
                await run("playerctl", *mpris)
            except RuntimeError:
                await run("wtype", "-s", "65", "-k", fallback, "-s", "20")
        else:
            raise ValueError("No current player")
