"""Exercise the local Ask AI fallback with no assistant, model or library."""
import asyncio
import re
import subprocess

from visus_wayland import run


async def picks(tv):
    def region(box):
        return subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)

    def pixels(box, color):
        # Alpha blending over the moving background can round down by 1–2.
        pattern = b"".join(b"[%c-%c]" % (c - 2, min(255, c + 1)) for c in bytes.fromhex(color))
        return len(re.findall(pattern, region(box)))

    def mood(index):
        return pixels(f"{190 + index * 390},425 360x250", "83f7d1") > 900

    tv.start("wtype", "-s", "45000")
    for size in (100, 80):
        await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=size == 100,
                       wallpaper="solid", textSize=size, saver=0, timeout=0),
                       active="", spotifyPid=0, remoteEnabled=False)
        await tv.keys("Down", "Down", "Right", "Right", "Return")
        await tv.wait_for(lambda: mood(0))
        # The orbit moves without input; disabled animations must freeze it.
        await asyncio.sleep(.6)
        orbit = region("870,40 180x180")
        await asyncio.sleep(.38)
        assert (orbit != region("870,40 180x180")) == (size == 100)
        rows = set()
        for i in range(4):
            if i:
                await tv.keys("Right")
            await tv.wait_for(lambda: mood(i))
            await tv.keys("Return")
            await tv.wait_for(lambda: pixels("210,255 360x500", "83f7d1") > 4000)
            await asyncio.sleep(.45)
            rows.add(pixels("245,315 235x90", "eff6ff"))
            await tv.keys("Right", "Return")
            await tv.wait_for(lambda: pixels("420,305 1000x330", "112139") > 200000)
            await tv.keys("Escape")
            await tv.wait_for(lambda: pixels("590,255 360x500", "83f7d1") > 4000)
            await tv.keys("Escape")
            await tv.wait_for(lambda: mood(i))
        assert len(rows) == 4, "Each mood needs different suggestions"
        await tv.keys("Escape", "Return")
        await tv.wait_for(lambda: mood(0))
        # Back during the staggered entrance must not reopen the row later.
        await tv.keys("Return", "Escape")
        await asyncio.sleep(.65)
        assert mood(0)
        assert not tv.calls.read_text(), "Offline picks must not send requests or launch media"
        await tv.keys("Escape", "Escape")
    print("Ask AI: four offline moods, card focus, details, Back and Apps restoration passed")


run(picks)
