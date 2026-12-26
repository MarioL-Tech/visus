"""Real local mpv and Core, generated files, private Wayland and silent audio."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

from visus_display import require_private

require_private()
from visus_wayland import DASHBOARD, run

sys.path.insert(0, str(DASHBOARD.parent / "core"))
from server import Core

if len(sys.argv) != 2:
    sys.exit("Usage: visus-playback.py PATH-TO-BUILT-ETC/visus/mpv-input.conf")
bindings = Path(sys.argv[1]).resolve(strict=True)


async def check(tv):
    os.environ.clear()
    os.environ.update(tv.env)
    videos = tv.root / "Videos"
    music = tv.root / "Music"
    videos.mkdir()
    music.mkdir()
    movie = videos / "Long keyframes.mp4"
    song = music / "Song.wav"
    broken = videos / "Damaged.mp4"
    broken.write_bytes(b"not a movie")
    # Widely separated keyframes make approximate ten-second jumps obvious.
    ffmpeg = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i"]
    subprocess.run([*ffmpeg, "color=blue:s=320x180:r=12", "-t", "60", "-g", "240",
                    "-c:v", "libx264", "-threads", "2", str(movie)], check=True)
    subprocess.run([*ffmpeg, "sine=frequency=440", "-t", "30", str(song)], check=True)
    core = Core(tv.root, tv.root)
    media = core.media
    spawn = asyncio.create_subprocess_exec
    player = shutil.which("mpv")
    assert player

    async def launch(program, *args, **kwargs):
        if program != "mpv":
            return await spawn(program, *args, **kwargs)
        args = list(args)
        args.remove("--hwdec=auto-safe")
        args[args.index("--input-conf=/etc/visus/mpv-input.conf")] = "--input-conf=" + str(bindings)
        return await spawn(player, "--ao=null", "--vo=wlshm", "--hwdec=no", *args, **kwargs)

    async def play(path):
        await core.handle("media.play", {"folder": path.parent.name, "file": path.name}, True)
        return media.player

    async def query(*command):
        reader, writer = await asyncio.open_unix_connection(media.socket)
        try:
            writer.write(json.dumps({"command": command, "request_id": 1}).encode() + b"\n")
            await writer.drain()
            while line := await reader.readline():
                reply = json.loads(line)
                if reply.get("request_id") == 1:
                    return reply.get("data")
            raise AssertionError("mpv exited")
        finally:
            writer.close()
            await writer.wait_closed()

    async def ready(path):
        await play(path)
        async with asyncio.timeout(8):
            while media.player.returncode is None:
                try:
                    position = await query("get_property", "time-pos")
                    if position is not None:
                        return position
                except (FileNotFoundError, ConnectionRefusedError):
                    pass
                await asyncio.sleep(.05)
        raise AssertionError("mpv failed to start")

    async def paused_at(seconds):
        await asyncio.sleep(.3)
        assert await query("get_property", "pause")
        position = await query("get_property", "time-pos")
        assert abs(position - seconds) < .25, (seconds, position)

    async def control(command):
        with patch("server.run", return_value="Volume: 0.40"):
            state = await core.handle("remote.state", {}, False)
        await core.handle("remote.media", {"command": command, "mediaView": state["mediaView"]}, False)

    async def ended(process):
        code = await asyncio.wait_for(process.wait(), 6)
        await tv.wait_for(lambda: core.last_active == "")
        assert media.player is None and not media.socket.exists()
        return code

    with patch("asyncio.create_subprocess_exec", side_effect=launch):
        task = asyncio.create_task(core.poll())
        try:
            assert await ready(movie) < 2

            def blue_picture():
                ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "936,520 48x40", "-"])
                rgb = ppm[-48 * 40 * 3:]
                return max(rgb[::3]) < 40 and max(rgb[1::3]) < 40 and min(rgb[2::3]) > 200

            await tv.wait_for(blue_picture)
            await tv.keys("Return")
            start = await query("get_property", "time-pos")
            await paused_at(start)
            await control("forward")
            await paused_at(start + 10)
            await tv.keys("Right")
            await paused_at(start + 20)
            await tv.keys("Left")
            await paused_at(start + 10)
            await control("rewind")
            await paused_at(start)
            await control("playpause")
            await asyncio.sleep(.5)
            assert await query("get_property", "time-pos") > start + .2
            print("Video pause, precise IPC and arrow seeks, resume passed")

            await control("playpause")
            await query("seek", 24, "absolute+exact")
            await paused_at(24)
            await core.handle("app.home", {}, True)
            assert 23.9 <= await ready(movie) < 26
            playing = media.player
            await tv.keys("Escape")
            assert await ended(playing) == 0
            assert 23.9 <= await ready(movie) < 28
            await query("seek", 59, "absolute+exact")
            assert await ended(media.player) == 0
            assert await ready(movie) < 2
            await query("seek", 20, "absolute+exact")
            await asyncio.sleep(.4)
            await control("stop")
            assert 20 <= await ready(movie) < 23
            await control("stop")
            os.utime(movie, (1000000000, 1000000000))
            assert await ready(movie) < 2
            print("Home and Back resume, completion and changed-file reset passed")

            assert await ready(song) < 2
            assert await query("get_property", "audio-params/samplerate") == 44100
            await control("playpause")
            start = await query("get_property", "time-pos")
            await control("forward")
            await paused_at(start + 10)
            await control("stop")
            assert await ready(song) < 2
            await query("seek", 29, "absolute+exact")
            assert await ended(media.player) == 0
            print("Music seeking, restart and natural exit passed")

            assert await ended(await play(broken)) != 0
            assert core.overlay("status", {})["overlay"]["text"] == "Could not play this file"
            assert await ready(movie) < 2
            print("Unreadable movie reported, next launch passed")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await media.home()


run(check, replies=None)
