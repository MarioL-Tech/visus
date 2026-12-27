"""Dock routes with the real dashboard, disposable files and a stub Core."""
import shutil
import subprocess
import sys

from visus_wayland import run, wait_for_dock


async def dock(tv):
    for folder, name in (("Videos", "movie.mp4"), ("Music", "song.wav")):
        path = tv.calls.parent / folder
        path.mkdir(exist_ok=True)
        (path / name).touch()

    keys = tv.keys
    pinned = ["prime", "joyn", "youtube", "netflix", "spotify", "jellyfin"]
    prefs = dict(homeLayout="dock", animations=True, wallpaper="aurora",
                 textSize=100, saver=0, timeout=0)
    await tv.event("snapshot", preferences=prefs, shortcuts=pinned, active="",
                   spotifyPid=0, remoteEnabled=True)
    await wait_for_dock(tv)
    await keys("Right", "Down")
    assert not tv.calls.read_text(), "Down alone must not start playback or sharing"
    await keys("Return")
    assert not tv.calls.read_text(), "Opening Videos must not launch a pinned app"
    await keys("Return")
    await tv.expect("media.play", {"folder": "Videos", "file": "movie.mp4"})
    await keys("Escape", "Right", "Return", "Return")
    await tv.expect("media.play", {"folder": "Music", "file": "song.wav"})
    await keys("Escape", "Right", "Return")
    await tv.expect("photo.open", {})
    await keys("Right", "Return")
    await tv.expect("video.open", {})
    await keys("Down", "Return")
    await tv.expect("screen.open", {})
    await keys("Escape", "Return")
    await tv.expect("app.launch", {"id": "joyn"})

    # Down from Spotify goes back to the same pin, not into Apps.
    await tv.event("active", spotifyPid=333)
    await keys("Up", "Down", "Return")
    await tv.expect("app.launch", {"id": "joyn"})
    await keys("Down", "Right", "Right", "Right", "Return")
    assert not tv.calls.read_text(), "Receiving video must remain blocked with Spotify"
    await keys("Down", "Return")
    assert not tv.calls.read_text(), "Screen sharing must remain blocked with Spotify"
    await keys("Escape")
    await tv.event("snapshot", preferences=dict(prefs, animations=False), shortcuts=pinned,
                   active="", spotifyPid=0, remoteEnabled=False)
    await keys("Down", "Right", "Right", "Return", "Right", "Return")
    assert not tv.calls.read_text(), "Receiving requires a configured remote"
    await keys("Escape", "Return")
    await tv.expect("app.launch", {"id": "joyn"})

    # Quick launch follows the media row. Swap the first two pins using
    # only the stub Core; both slots and all other pins must survive.
    await keys("Down", "Down", "Return", "Return", "Down", "Down", "Return")
    await tv.expect("shortcuts.set", {"ids": ["joyn", "prime", *pinned[2:]]})
    print("Dock files, sharing gates, widget return and custom pin focus passed")


PIN_REPLY = r"""
if [ "$1" = shortcuts.set ]; then
    echo "$1 $2" >> calls
    while [ -e hold ]; do sleep .05; done
    if [ -e fail ]; then exit 1; fi
    printf '%s\n' "$2" | sed 's/"ids"/"shortcuts"/'
    exit 0
fi
"""


async def pins(tv, layout):
    """The CLI can settle before or after its independent watch event."""
    keys = tv.keys
    root = tv.calls.parent
    original = ["netflix", "youtube", "jellyfin", "prime", "disney", "spotify"]
    swapped = ["youtube", "netflix", *original[2:]]
    third = [*swapped[:2], "joyn", *original[3:]]
    prefs = dict(homeLayout=layout, animations=False, wallpaper="solid", saver=0, timeout=0)
    tv.start("wtype", "-s", "120000")  # Keep a keyboard attached between presses.

    def focused(box):
        data = subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)
        return data.count(bytes.fromhex("83f7d1")) > 350

    async def snapshot(ids):
        await tv.event("snapshot", preferences=prefs, shortcuts=ids, active="", spotifyPid=0)

    async def watch(ids):
        await tv.event("shortcuts", shortcuts=ids)

    async def edit():
        await tv.event("navigate", page="home")
        if layout == "dock":
            await wait_for_dock(tv)
            await keys("Down", "Down")
        else:
            await keys("Right", "Right")
            await tv.wait_for(lambda: focused("980,560 380x24"))  # Apps
            await keys("Return")
            for y in (345, 511, 677):
                await tv.wait_for(lambda: focused(f"105,{y} 380x33"))
                await keys("Down")
        await tv.wait_for(lambda: focused("105,840 380x33"))  # Quick launch
        await keys("Return")
        await tv.wait_for(lambda: focused("100,345 520x25"))  # First pin
        quiet("open editor")

    def quiet(reason):
        assert not tv.calls.read_text(), (layout, reason, tv.calls.read_text())

    def hint():
        return subprocess.check_output(
            ["grim", "-t", "ppm", "-g", "94,969 1370x52", "-"], env=tv.env)

    def ended():
        # A visible retirement message replaces the short slot number.
        return focused("295,182 420x46")

    async def choose_joyn():
        await tv.wait_for(lambda: focused("100,345 520x25"))  # First pin
        await keys("Return", "Down", "Down")
        await tv.wait_for(lambda: focused("100,675 520x30"))  # Joyn
        assert not ended()

    await snapshot(original)
    await edit()
    await choose_joyn()  # Replace Netflix with Joyn.
    await watch(swapped)
    await tv.wait_for(ended)
    await keys("Return")
    quiet("changed slot")

    for change in ("other", "ABA", "disconnect", "reconnect"):
        await watch(original)
        await choose_joyn()
        if change == "other":
            await watch([*original[:5], "browser"])
        elif change == "ABA":
            await watch(swapped)
            await watch(original)
        else:
            await tv.reconnect()
            await snapshot(original if change == "disconnect" else swapped)
        await tv.wait_for(ended)
        await keys("Return")
        quiet(change)

    await watch(original)
    await keys("Return", "Escape")
    quiet("Back")
    blank = hint()
    await keys("Return", "Right", "Return")
    await tv.expect("shortcuts.set", {"ids": swapped})
    saving = hint()
    assert saving != blank
    # CLI success alone: changing only slot 3 would undo the swap.
    await keys("Right", "Right", "Return", "Down", "Down", "Return")
    quiet("missing watch")
    await tv.wait_for(lambda: hint() not in (blank, saving))
    await keys("Escape", "Return", "Return", "Return")
    quiet("timeout and editor re-entry")
    await watch(swapped)
    await edit()
    await keys("Right", "Right", "Return", "Down", "Down", "Return")
    await tv.expect("shortcuts.set", {"ids": third})
    await watch(third)
    quiet("deliberate replacement")

    # Reverse the swap deliberately. A matching watch alone is not
    # settlement. A later differing list also supersedes that match.
    restored = [*original[:2], *third[2:]]
    for supersede in (False, True):
        await watch(third)
        if not supersede:
            await keys("Left", "Left")
        hold = root / "hold"
        hold.touch()
        try:
            await keys("Return", "Right", "Right", "Return")
            await tv.expect("shortcuts.set", {"ids": restored})
            await watch(restored)
            await keys("Return", "Return")
            quiet("watch before exit")
            if supersede:
                await watch(third)
        finally:
            hold.unlink()
        if supersede:
            await keys("Return", "Return")
            quiet("superseded match")
            await tv.reconnect()
            await snapshot(restored)
        await tv.wait_for(lambda: hint() == blank)
        quiet("settled")

    # A failed client is not proof of non-delivery. Do not retry on
    # Home, failed exit, leaving the editor or receiving a snapshot.
    fail = root / "fail"
    fail.touch()
    await keys("Return", "Right", "Return")
    await tv.expect("shortcuts.set", {"ids": third})
    await tv.wait_for(lambda: hint() not in (blank, saving))
    await keys("Return", "Return", "Home")
    await tv.expect("app.home", {})
    fail.unlink()
    await edit()
    await keys("Return", "Return")
    quiet("failed exit")
    await tv.reconnect()
    await snapshot(restored)
    await keys("Return", "Return")
    quiet("different snapshot after failure")
    unmatched = hint()
    assert unmatched not in (blank, saving)
    await tv.reconnect()
    await snapshot(third)
    await tv.wait_for(lambda: hint() == blank)
    quiet("matching snapshot after failure")
    # These are the current pins, not a delivery receipt. Only a fresh
    # selection can issue a new swap.
    await keys("Return", "Right", "Right", "Return")
    await tv.expect("shortcuts.set", {"ids": restored})
    await watch(restored)
    await tv.wait_for(lambda: hint() == blank)

    # Remove only the disposable client, not the existing watch. The
    # pinned Process may emit neither started nor exited on failed exec.
    client = root / "visusctl"
    saved = client.rename(root / "saved-client")
    try:
        assert shutil.which("visusctl", path=tv.env["PATH"]) is None
        await keys("Return", "Right", "Return")
        await tv.wait_for(lambda: hint() == saving)
    finally:
        saved.rename(client)
    await tv.reconnect()
    await snapshot(third)
    await tv.wait_for(lambda: hint() not in (blank, saving, unmatched))
    await keys("Return", "Return", "Escape")
    quiet("missing client exit despite matching snapshot")
    await tv.wait_for(lambda: focused("105,840 380x33"))
    await keys("Return", "Return", "Return", "Home")
    await tv.expect("app.home", {})
    quiet("no replay")
    assert (root / "watches").read_text().splitlines() == ["ready"] * 7

    log = (root / "log").read_text(errors="replace")
    assert not any(word in log for word in ("TypeError", "ReferenceError", "Binding loop", "Invalid Core event"))
    print(layout, "stale picker, missing and superseded updates, both orders and fresh swaps passed")


if sys.argv[1:] == ["--pins"]:
    for layout in ("dock", "classic"):
        run(lambda tv: pins(tv, layout), replies=PIN_REPLY)
else:
    run(dock)
