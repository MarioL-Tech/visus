"""Dock routes with the real dashboard, disposable files and a stub Core."""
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


run(dock)
