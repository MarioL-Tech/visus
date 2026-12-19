"""Exclusive TV-approved receiver for a photo or a sequential video."""
import secrets
import tempfile
import time
from pathlib import Path

from aiohttp import web

from video import MAX_BYTES, STALL, VideoPipe


CHUNK = 96 * 1024


class PhotoReceiver:
    def __init__(self, runtime, emit):
        self.video = False
        self.pipe = None
        self.runtime = runtime
        self.emit = emit
        self.phase = ""
        self.file = None
        self.owner = None
        self.id = ""
        self.deadline = 0
        # A previous Core process may have crashed during a transfer.
        for path in runtime.glob("visus-photo-*.ppm"):
            path.unlink(missing_ok=True)

    def publish(self, phase, seconds):
        self.phase = phase
        self.deadline = time.monotonic() + seconds
        self.emit("photo", private=True, photo=self.snapshot())

    def snapshot(self):
        if not self.phase:
            return None
        state = {"phase": self.phase, "id": self.id}
        if self.video:
            state["video"] = True
        if self.owner and self.video:
            state.update(sender=self.sender, bytes=self.size)
        elif self.owner:
            state.update(sender=self.sender, width=self.width, height=self.height,
                         percent=self.offset * 100 // self.size)
        if self.phase == "showing":
            state["source"] = Path(self.file.name).as_uri()
        return state

    def close(self):
        if self.pipe:
            self.pipe.close()
            self.pipe = None
        self.video = False
        if self.file:
            self.file.close()
            self.file = None
        self.owner = None
        self.id = ""
        if self.phase:
            self.publish("", 0)

    def expire(self):
        if self.pipe and self.pipe.player and self.pipe.player.returncode is not None:
            self.close()
        elif self.phase and time.monotonic() >= self.deadline:
            self.close()

    def open(self, video=False):
        self.expire()
        if self.phase:
            raise ValueError("Receiver busy")
        self.id = secrets.token_hex(12)
        self.video = video
        self.publish("waiting", 90)

    def offer(self, key, sender, data):
        self.expire()
        if self.phase != "waiting":
            raise web.HTTPConflict()
        if self.video:
            if set(data) != {"bytes"} or type(data["bytes"]) is not int or not 32 <= data["bytes"] <= MAX_BYTES:
                raise ValueError("Invalid video size")
            self.size = data["bytes"]
        else:
            width, height = data["width"], data["height"]
            if (set(data) != {"width", "height"} or type(width) is not int or type(height) is not int
                    or not 1 <= width <= 1920 or not 1 <= height <= 1080):
                raise ValueError("Invalid photo dimensions")
            self.width, self.height = width, height
            self.size = width * height * 3
        self.offset = 0
        self.owner = key
        self.sender = sender
        self.id = secrets.token_hex(12)
        self.publish("offered", 30)
        return {"id": self.id, "chunk": CHUNK}

    def approve(self, identifier):
        self.expire()
        if self.phase != "offered" or self.id != identifier:
            raise ValueError("No matching offer")
        if self.video:
            self.pipe = VideoPipe()
            self.publish("receiving", STALL)
            return
        # No client-controlled names, codecs, URLs or metadata. Qt reads a
        # fixed binary PPM from the session's private runtime directory.
        self.file = tempfile.NamedTemporaryFile(dir=self.runtime, prefix="visus-photo-", suffix=".ppm")
        try:
            self.file.write(f"P6\n{self.width} {self.height}\n255\n".encode("ascii"))
            self.publish("receiving", 60)
        except OSError:
            self.close()
            raise

    def check(self, key, identifier):
        self.expire()
        if not self.phase or self.owner != key or self.id != identifier:
            raise web.HTTPGone()
        return {"phase": self.phase}

    def append(self, key, identifier, offset, pixels):
        self.check(key, identifier)
        if self.video or self.phase != "receiving" or self.offset != offset:
            raise web.HTTPConflict()
        if len(pixels) != min(CHUNK, self.size - self.offset):
            raise ValueError("Unexpected photo chunk")
        try:
            self.file.write(pixels)
            self.offset += len(pixels)
            if self.offset == self.size:
                self.file.flush()
                self.publish("showing", 300)
            elif self.offset % (CHUNK * 4) == 0:
                self.emit("photo", private=True, photo=self.snapshot())
        except OSError:
            self.close()
            raise
        return {"phase": self.phase, "offset": self.offset}

    async def stream(self, key, identifier, offset, block):
        self.check(key, identifier)
        if not self.pipe or self.phase != "receiving" or self.offset != offset or self.pipe.busy:
            raise web.HTTPConflict()
        if len(block) != min(CHUNK, self.size - offset):
            raise ValueError("Unexpected video chunk")
        pipe = self.pipe
        last = offset + len(block) == self.size
        try:
            await pipe.write(block, self.size, last)
            self.check(key, identifier)
        except BaseException:
            if self.pipe is pipe:
                self.close()
            raise
        self.offset += len(block)
        if last:
            self.publish("playing", max(0, pipe.end - time.monotonic()))
        else:
            self.deadline = min(pipe.end, time.monotonic() + STALL)
        return {"phase": self.phase, "offset": self.offset}
