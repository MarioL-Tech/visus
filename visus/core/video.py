"""One sequential MP4 pipe. Never resolve a sender-supplied path or URL."""
import asyncio
import os
from pathlib import Path
import time

from aiohttp import web


MAX_BYTES = 2 * 1024**3
MAX_SECONDS = 2 * 60 * 60
STALL = 45


def check_header(block, size):
    # Require a progressive ISO BMFF prefix. This is format triage only.
    # All actual parsing and decoding belongs inside the restricted player.
    pos = 0
    while pos + 8 <= len(block):
        length = int.from_bytes(block[pos:pos + 4], "big")
        kind = block[pos + 4:pos + 8]
        if length < 8 or pos + length > size:
            break
        if not pos:
            if kind != b"ftyp" or length < 16:
                break
        elif kind == b"moov" and length > 8:
            return
        elif kind not in (b"free", b"skip", b"wide"):
            break
        pos += length
    raise ValueError("Expected a fast-start MP4")


def player_command():
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ["WAYLAND_DISPLAY"]
    if not wayland.startswith("wayland-") or not wayland[8:].isdigit():
        raise ValueError("Expected a local Wayland display")
    # No host home, session bus, GPU device, Core socket or network. Expose
    # only display and sound sockets, read-only software and fixed bindings.
    return [
        "prlimit", "--as=3221225472", "--core=0", "--nofile=256", "--",
        "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--ro-bind", "/nix/store", "/nix/store", "--proc", "/proc", "--dev", "/dev",
        "--size", "16777216", "--tmpfs", "/tmp", "--dir", "/run/visus",
        "--ro-bind", str(runtime / wayland), "/run/visus/wayland-0",
        "--ro-bind", str(runtime / "pulse/native"), "/run/visus/audio",
        "--ro-bind", "/etc/visus/mpv-input.conf", "/input.conf",
        "--setenv", "XDG_RUNTIME_DIR", "/run/visus", "--setenv", "HOME", "/tmp",
        "--setenv", "WAYLAND_DISPLAY", "wayland-0", "--setenv", "PULSE_SERVER", "unix:/run/visus/audio",
        os.environ["VISUS_STREAM_PLAYER"], "--no-config", "--no-load-scripts", "--no-ytdl",
        "--no-terminal", "--no-input-default-bindings", "--input-conf=/input.conf", "--no-osc",
        "--no-access-references", "--no-sub-auto", "--no-audio-file-auto", "--sid=no",
        "--demuxer=lavf", "--demuxer-lavf-format=mov", "--demuxer-max-bytes=8MiB",
        "--vo=wlshm", "--ao=pulse", "--fullscreen", "--title=Visus shared video", "--", "-",
    ]


class VideoPipe:
    def __init__(self):
        self.player = None
        self.closed = False
        self.busy = False
        self.end = time.monotonic() + MAX_SECONDS

    def close(self):
        self.closed = True
        if self.player and self.player.returncode is None:
            try:
                self.player.kill()
            except ProcessLookupError:
                pass

    async def write(self, block, size, last):
        if self.busy:
            raise web.HTTPConflict()
        self.busy = True
        try:
            if not self.player:
                check_header(block, size)
                self.player = await asyncio.create_subprocess_exec(
                    *player_command(), stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                if self.closed:
                    self.close()
                    raise web.HTTPGone()
            self.player.stdin.write(block)
            await asyncio.wait_for(self.player.stdin.drain(), STALL)
            if last:
                self.player.stdin.close()
        finally:
            self.busy = False
