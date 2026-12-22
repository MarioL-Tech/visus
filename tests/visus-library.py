"""Real local-library navigation, with a stub Core and disposable files."""
import asyncio
import subprocess

from visus_wayland import run, wait_for_dock


async def library(tv):
    root = tv.calls.parent
    videos, music = root / "Videos", root / "Music"
    videos.mkdir(exist_ok=True)
    music.mkdir(exist_ok=True)
    for name in ("000.mp3", "000.txt", ".hidden.mp4", "000.mp4.bak"):
        (videos / name).touch()
    (videos / "000.mp4").mkdir()
    (music / "000.mp4").touch()
    (music / "000.txt").touch()
    keys = tv.keys

    async def play(folder, name):
        await keys("Return")
        await tv.expect("media.play", {"folder": folder, "file": name})

    def visible_selection():
        # A long straight section of the highlighted outline must be in view.
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "88,410 1744x538", "-"], env=tv.env)
        return ppm.count(bytes.fromhex("83f7d1")) > 6000

    await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=True,
                   wallpaper="aurora", textSize=100, saver=0, timeout=0), active="", spotifyPid=0)
    await wait_for_dock(tv)
    await keys("Down", "Return", "Right", "Down", "Return")
    assert not tv.calls.read_text(), "Empty or unsupported entries must not launch"
    first = videos / "001.MP4"
    first.touch()
    await tv.wait_for(visible_selection)
    await play("Videos", first.name)
    first.unlink()
    await tv.wait_for(lambda: not visible_selection())
    await keys("Return")
    assert not tv.calls.read_text(), "Removed file remained playable"

    for folder, path, ext in (("Videos", videos, ".mkv"), ("Music", music, ".FLAC")):
        if path == music:
            await keys("Escape", "Right", "Return")
        names = [f"{i:03} – Grüße & Test{ext}" for i in range(1, 103)]
        names[-1] = "102 " + "A long title " * 14 + ext
        for name in reversed(names):
            (path / name).touch()
        await tv.wait_for(visible_selection)
        await keys("Left")
        await play(folder, names[0])
        await keys("Right", "Down")
        await play(folder, names[6])
        # At repeat speed, OK must not open a file far below the viewport.
        for key, presses in (("Down", 25), ("Right", 15)):
            subprocess.run(["wtype", "-s", "140", *(["-k", key, "-s", "45"] * presses)],
                           env=tv.env, check=True)
            await asyncio.sleep(.2)
            assert visible_selection(), f"Selection scrolled out of view after rapid {key}"
            if key == "Down":
                await play(folder, names[31])
        await keys("Down")
        await play(folder, names[-1])
        await keys("Left", "Up")
        await play(folder, names[-7])
        await keys("Escape", "Return")
        await tv.wait_for(visible_selection)
        await play(folder, names[0])
    print("Local library filters, live arrivals, page jumps and selection passed")


run(library)
