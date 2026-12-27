"""Real local-library navigation, with a stub Core and disposable files."""
import asyncio
import subprocess
import sys

from visus_wayland import run, virtual_pointer, wait_for_dock


async def library(tv):
    # Keep a keyboard attached while returning to the animated Apps grid.
    tv.start("wtype", "-s", "90000")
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

    def media_tile(column):
        # Wait for the Apps grid to restore Videos and then select Music.
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g",
            f"{145 + 440 * column},683 300x10", "-"], env=tv.env)
        return ppm.count(bytes.fromhex("83f7d1")) > 600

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
            await keys("Escape")
            await tv.wait_for(lambda: media_tile(0))
            await keys("Right")
            await tv.wait_for(lambda: media_tile(1))
            await keys("Return")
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


def highlighted_title(tv):
    # Both straight borders of one fully visible 98px row. Compare its
    # actual rendered text with a single-file reference, not a tile color.
    ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "180,410 800x538", "-"], env=tv.env)
    pixels = ppm.split(b"\n", 3)[-1]
    stride = 800 * 3
    border = bytes.fromhex("83f7d1") * 800
    edges = [i for i in range(538) if pixels[i * stride:(i + 1) * stride] == border]
    if len(edges) != 6 or edges[-1] - edges[0] != 97:
        return None
    top = edges[0]
    return pixels[(top + 12) * stride:(top + 86) * stride]


async def deep_focus(tv):
    folder = tv.calls.parent / "Videos"
    folder.mkdir()

    def counter():
        return subprocess.check_output(["grim", "-t", "ppm", "-g", "1560,336 272x50", "-"], env=tv.env)

    target = "095.mp4"
    for layout in ("classic", "dock"):
        await tv.event("snapshot", active="", spotifyPid=0, preferences=dict(
            homeLayout=layout, animations=False, wallpaper="solid", saver=0, timeout=0))
        await tv.event("navigate", page="home")
        if layout == "dock":
            await wait_for_dock(tv)
            await tv.keys("Down")
        await tv.keys("Return")
        references = []
        for name in ("000.mp4", "096.mp4", target):
            await tv.keys("Return")
            assert not tv.calls.read_text(), "Empty folder dispatched a file"
            path = folder / name
            path.touch()
            await tv.wait_for(lambda: highlighted_title(tv) is not None)
            references.append(highlighted_title(tv))
            await tv.keys("Return")
            await tv.expect("media.play", {"folder": "Videos", "file": name})
            path.unlink()
            await tv.wait_for(lambda: highlighted_title(tv) is None)
        assert None not in references and len(set(references)) == 3, "The title probe cannot distinguish files"
        for i in range(102):
            (folder / f"{i:03}.mp4").touch()
        await tv.wait_for(lambda: highlighted_title(tv) == references[0])
        subprocess.run(["wtype", "-s", "140", *(["-k", "Right", "-s", "50"] * 19)],
                       env=tv.env, check=True)
        await tv.wait_for(lambda: highlighted_title(tv) == references[2])
        await tv.keys("Return")
        await tv.expect("media.play", {"folder": "Videos", "file": target})
        incoming = folder / "001-extra.mp4"
        before = counter()
        incoming.touch()
        await tv.wait_for(lambda: counter() != before and highlighted_title(tv) == references[2])
        await tv.keys("Down")
        await tv.wait_for(lambda: highlighted_title(tv) == references[1])
        await tv.keys("Up")
        await tv.wait_for(lambda: highlighted_title(tv) == references[2])
        await tv.keys("Return")
        await tv.expect("media.play", {"folder": "Videos", "file": target})
        incoming.unlink()
        await tv.wait_for(lambda: counter() == before and highlighted_title(tv) == references[2])
        await tv.keys("Return")
        await tv.expect("media.play", {"folder": "Videos", "file": target})
        await tv.event("navigate", page="home")
        for i in range(102):
            (folder / f"{i:03}.mp4").unlink()
    print("Classic and Dock repeated arrivals, rendered deep focus and exact OK passed")


def selected_row(tv, index):
    # More than one Home tile: only a full-width three-pixel file border.
    ppm = subprocess.check_output(["grim", "-t", "ppm", "-g",
        f"120,{410 + 110 * index} 1650x5", "-"], env=tv.env)
    return ppm.count(bytes.fromhex("83f7d1")) > 3000


async def reconnect(tv):
    """Only a fresh OK may start the same highlighted file after a rescan."""
    folder = tv.calls.parent / "Videos"
    folder.mkdir()
    for i in range(5):
        (folder / f"{i}.mp4").touch()
    name = "2 – Grüße #100%.mp4"
    (folder / "2.mp4").rename(folder / name)
    for layout in ("classic", "dock"):
        prefs = dict(homeLayout=layout, animations=False, wallpaper="solid", saver=0, timeout=0)
        await tv.event("snapshot", active="", spotifyPid=0, preferences=prefs)
        await tv.event("navigate", page="home")
        if layout == "dock":
            await wait_for_dock(tv)
            await tv.keys("Down")
        await tv.keys("Return")
        await tv.wait_for(lambda: selected_row(tv, 0))
        await tv.keys("Down", "Down")
        await tv.wait_for(lambda: selected_row(tv, 2))
        await tv.reconnect()
        incoming = folder / "00.mp4"
        incoming.touch()
        await tv.wait_for(lambda: selected_row(tv, 3))
        await tv.keys("Return")
        await tv.event("snapshot", active="", spotifyPid=0, preferences=prefs)
        assert not tv.calls.read_text(), "Offline OK replayed"
        assert selected_row(tv, 3)
        await tv.keys("Return")
        await tv.expect("media.play", {"folder": "Videos", "file": name})
        incoming.rename(folder / "5.mp4")
        await tv.wait_for(lambda: selected_row(tv, 2))
        (folder / name).unlink()
        await tv.wait_for(lambda: not selected_row(tv, 2))
        await tv.keys("Return")
        assert not tv.calls.read_text(), "Removed selection launched a different file"
        await tv.keys("Down")
        await tv.wait_for(lambda: selected_row(tv, 0))
        await tv.keys("Return")
        await tv.expect("media.play", {"folder": "Videos", "file": "0.mp4"})
        await tv.event("navigate", page="home")
        await tv.event("navigate", page="home")
        if layout == "dock":
            await wait_for_dock(tv)
        assert not selected_row(tv, 0) and not tv.calls.read_text()
        (folder / "5.mp4").rename(folder / name)
    print("Library reconnect, live resort, removal and repeated Home passed")


async def pointer(tv):
    """Press row 1 and change its name or interrupt focus before release."""
    root = tv.calls.parent
    folder = root / "Videos"
    folder.mkdir()
    a, b = "A – Grüße #100%.mp4", "B.mp4"
    for name in ("0.mp4", a, b):
        (folder / name).touch()
    tv.start("wtype", "-s", "90000")
    writer, move, click = await virtual_pointer(root, tv.env)

    def pixels(box):
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)
        return ppm.split(b"\n", 3)[-1]

    def title(index):
        # Compare actual rendered, unhighlighted titles. A directory event
        # alone doesn't tell us when the delegate has changed.
        return pixels(f"185,{422 + index * 110} 600x72")

    async def button(pressed):
        if pressed:
            move(1080, 569)
            await writer.drain()
            await asyncio.sleep(.2)
        click(states=(int(pressed),))
        await writer.drain()
        await asyncio.sleep(.25 if pressed else .5)

    async def play(name):
        await tv.expect("media.play", {"folder": "Videos", "file": name})

    try:
        for layout in ("classic", "dock"):
            prefs = dict(homeLayout=layout, animations=False, wallpaper="solid", saver=0, timeout=0)
            await tv.event("snapshot", preferences=prefs, active="", spotifyPid=0)
            for change in ("resort", "resort-back", "remove", "menu", "notice"):
                await tv.event("navigate", page="home")
                if layout == "dock":
                    await wait_for_dock(tv)
                    await tv.keys("Down")
                await tv.keys("Return")
                await tv.wait_for(lambda: selected_row(tv, 0))
                first, second = title(1), title(2)
                assert first != second
                await button(True)
                assert not tv.calls.read_text()
                if change in ("resort", "resort-back"):
                    # Neither A nor B changes. The same delegate can show
                    # first A, then B, then even A again during one press.
                    (folder / "0.mp4").rename(folder / "Z.mp4")
                    await tv.wait_for(lambda: title(1) == second)
                    if change == "resort-back":
                        (folder / "Z.mp4").rename(folder / "0.mp4")
                        await tv.wait_for(lambda: title(1) == first)
                elif change == "remove":
                    (folder / a).unlink()
                    await tv.wait_for(lambda: title(1) == second)
                else:
                    # Check the panel itself, not unrelated changes to the clock.
                    region = "1400,500 300x80" if change == "menu" else "1400,120 300x50"
                    before = pixels(region)
                    if change == "menu":
                        panel = dict(id="menu", revision=1, type="ui", focus=True, remainingMs=20000,
                                     components=[dict(kind="grid", id="buttons", items=["Home", "Settings"])])
                        await tv.event("overlay", layers=dict(overlay=panel, handset=["home", "settings"]))
                    else:
                        panel = dict(id="notice", revision=1, type="system", focus=False, remainingMs=20000,
                                     components=[], text="Fixture")
                        await tv.event("overlay", layers=dict(overlay=panel))
                    await tv.wait_for(lambda: pixels(region) != before)
                    await tv.event("overlay", layers=dict(overlay=None))
                    await tv.wait_for(lambda: pixels(region) == before)
                assert not tv.calls.read_text()
                await button(False)
                if change == "notice":
                    await play(a)
                    continue
                assert not tv.calls.read_text(), (layout, change, tv.calls.read_text())
                assert selected_row(tv, 0), (layout, change)
                await button(True)
                assert not tv.calls.read_text()
                await button(False)
                await play(b if change in ("resort", "remove") else a)
                assert selected_row(tv, 1)
                if change == "resort":
                    # The fresh click remembered B. OK must follow it on resort.
                    (folder / "Z.mp4").rename(folder / "0.mp4")
                    await tv.wait_for(lambda: selected_row(tv, 2))
                    await tv.keys("Return")
                    await play(b)
                elif change == "remove":
                    (folder / a).touch()
            assert not tv.calls.read_text()
            print(layout, "four stale releases suppressed, four fresh clicks, passive click and keyboard OK passed")
        log = (root / "log").read_text(errors="replace")
        assert not any(error in log for error in ("TypeError", "ReferenceError", "Binding loop"))
    finally:
        writer.close()
        await writer.wait_closed()


DELAY = """
if [ "$1" = media.play ] && [ -f "$HOME/delay" ]; then
    trap 'touch "$HOME/withdrawn"; exit 1' TERM
    touch "$HOME/waiting"
    while [ -f "$HOME/delay" ]; do sleep .02; done
fi
"""


async def interruption(tv):
    root = tv.calls.parent
    (root / "Videos").mkdir()
    (root / "Videos" / "sample.mp4").touch()
    prefs = dict(homeLayout="dock", animations=False, wallpaper="solid", saver=0, timeout=0)
    await tv.event("snapshot", active="", spotifyPid=0, preferences=prefs)
    await wait_for_dock(tv)
    await tv.keys("Down", "Return")
    await tv.wait_for(lambda: selected_row(tv, 0))
    title = highlighted_title(tv)
    assert title is not None
    delay, waiting, withdrawn = (root / name for name in ("delay", "waiting", "withdrawn"))
    for reason in ("menu", "smart", "app", "watch", "back", "notice"):
        delay.touch()
        await tv.keys("Return")
        await tv.wait_for(waiting.exists)
        if reason == "watch":
            await tv.reconnect()
            await tv.event("snapshot", active="", spotifyPid=0, preferences=prefs)
        elif reason == "menu":
            panel = dict(id="fixture", revision=1, type="ui", focus=True, remainingMs=20000,
                         components=[dict(kind="grid", id="buttons", items=["Home", "Settings"])])
            await tv.event("overlay", layers=dict(overlay=panel, handset=["home", "settings"]))
            await tv.event("overlay", layers=dict(overlay=None))
        elif reason == "smart":
            await tv.event("smart-home")
            await tv.wait_for((root / "smart").exists)
            await tv.keys("Escape")
        elif reason == "app":
            await tv.event("active", active="jellyfin", spotifyPid=0)
            await tv.wait_for(lambda: not selected_row(tv, 0))
            await tv.event("active", active="", spotifyPid=0)
        elif reason == "back":
            await tv.keys("Escape")
        else:
            panel = dict(id="notice", revision=1, type="system", focus=False, remainingMs=2000,
                         components=[], text="Fixture")
            await tv.event("overlay", layers=dict(overlay=panel))
        delay.unlink()
        await tv.wait_for(lambda: withdrawn.exists() or tv.calls.stat().st_size)
        if reason != "notice":
            assert not tv.calls.read_text(), "Stale file start after " + reason
            withdrawn.unlink()
            waiting.unlink()
            if reason == "back":
                await tv.keys("Return")
            await tv.wait_for(lambda: highlighted_title(tv) == title)
            await tv.keys("Return")
        await tv.expect("media.play", {"folder": "Videos", "file": "sample.mp4"})
    print("Pending file starts interrupted by menu, Smart Home, app, watch and Back; passive notice passed")


async def continuity(tv, layout):
    """Real dashboard, local Core and private MPRIS. Never launch a media app."""
    import os
    from pathlib import Path
    import shlex
    from unittest.mock import AsyncMock, Mock, patch

    from aiohttp import web
    from visus_wayland import DASHBOARD, player

    runtime = tv.root / "visus"
    runtime.mkdir()
    client = shlex.join([sys.executable, "-B", str(DASHBOARD.parent / "core/client.py")])
    (tv.root / "visusctl").write_text(f"""#!/bin/sh
if [ "$1" = media.play ]; then echo play >> "$HOME/requests"; fi
{DELAY}
exec {client} "$@"
""")
    sys.path.insert(0, str(DASHBOARD.parent / "core"))
    from server import Core
    from transport import application

    commands, starts, pauses, moves = [], [], [], []
    bus, controls = await player(tv.env["DBUS_SESSION_BUS_ADDRESS"], 4242, commands)
    browser = Mock(pid=4242, returncode=None, wait=AsyncMock())
    paused = False
    ready = asyncio.Event()
    spawn = asyncio.create_subprocess_exec

    async def pause(apps):
        nonlocal paused
        assert apps.process is browser
        pauses.append(browser.pid)
        paused = True
        controls(True, status="Paused")
        return Mock(states=asyncio.StreamReader(), close=AsyncMock())

    async def move(pid, *, hide):
        assert pid == browser.pid and paused
        moves.append(hide)

    async def start(program, *args, **kwargs):
        if program == "wtype":
            return await spawn(program, *args, **kwargs)
        assert program == "mpv" and paused and moves[-1] and media.player is None
        name = Path(args[-1]).name
        starts.append(name)
        if name.startswith("01"):
            await asyncio.wait_for(ready.wait(), 4)
        if name.startswith("02"):
            raise FileNotFoundError(2, "Synthetic launch failure", program)
        return Mock(returncode=None, wait=AsyncMock())

    def selected(index):
        return selected_row(tv, index)

    with patch.dict(os.environ, tv.env, clear=True), patch("systeminfo.CONFIG", tv.root / "config-dir"), \
            patch("media.pause_spotify", pause), patch("media.move_spotify", move), \
            patch("media.run", new_callable=AsyncMock) as control, \
            patch("apps.Apps._status", return_value={}), patch("apps.Apps._launch", new_callable=AsyncMock) as launch, \
            patch("media.which", return_value="mpv"), patch("asyncio.create_subprocess_exec", start):
        core = Core(runtime, tv.root / "config-dir")
        core.notify = Mock(wraps=core.notify)
        media = core.media
        media.apps.current = "spotify"
        media.apps.process = browser
        await core.handle("app.home", {}, True)
        runner = web.AppRunner(application(core, DASHBOARD.parent / "remote", True),
                               access_log=None, shutdown_timeout=.2)
        await runner.setup()
        await web.UnixSite(runner, str(runtime / "core.sock")).start()
        poll = asyncio.create_task(core.poll())
        try:
            for folder, ext in (("Videos", ".mp4"), ("Music", ".flac")):
                directory = tv.root / folder
                directory.mkdir()
                for name in ("00", "01", "02", "03"):
                    (directory / (name + ext)).touch()
                (directory / "unsupported.txt").touch()
            # Keep a keyboard attached when the player covers Home.
            tv.start("wtype", "-s", "90000")
            tv.start("qs", "--path", str(DASHBOARD / "shell.qml"))
            await tv.wait_for(lambda: bool(core.subscribers))
            core.emit("preferences", preferences=dict(homeLayout=layout, animations=False,
                                                      wallpaper="solid", saver=0, timeout=0))
            if layout == "dock":
                await wait_for_dock(tv)
                await tv.keys("Down")
            else:
                def videos_ready():
                    ppm = subprocess.check_output(["grim", "-t", "ppm", "-g",
                        "115,600 12x12", "-"], env=tv.env)
                    return ppm.count(bytes.fromhex("83f7d1")) > 30

                await tv.wait_for(videos_ready)
            await tv.keys("Return")
            await tv.wait_for(lambda: selected(0))
            await tv.keys("Escape", "Right", "Return")
            await tv.wait_for(lambda: selected(0))
            await tv.keys("Down")
            await tv.wait_for(lambda: selected(1))
            try:
                await core.handle("media.play", {"folder": "Music", "file": "unsupported.txt"}, True)
            except ValueError:
                pass
            else:
                raise AssertionError("Unsupported file accepted")
            assert not starts and not pauses and not moves and not commands
            assert media.spotify_pid == browser.pid and not browser.terminate.called
            for index, result in ((1, 2), (2, None), (3, 0)):
                if index > 1:
                    await tv.keys("Down")
                await tv.wait_for(lambda: selected(index))
                await tv.keys("Return")
                await tv.wait_for(lambda: len(starts) >= index)
                if index == 1:
                    # Several independent OK presses can arrive while
                    # Core still awaits the foreground player.
                    await tv.keys("Return", "Return")
                    ready.set()
                    await tv.wait_for(lambda: not media.lock.locked())
                    assert len(starts) == 1, "Repeated OK restarted the player"
                assert starts[-1] == f"0{index}.flac"
                if result is not None:
                    await tv.wait_for(lambda: core.last_active == "mpv")
                    assert media.held.process is browser and media.spotify_pid == 0
                    media.player.returncode = result
                await tv.wait_for(lambda: media.spotify_pid == browser.pid and not media.lock.locked())
                await tv.wait_for(lambda: selected(index))
                assert len(starts) == len(pauses) == index and moves == [True, False] * index
                if result == 2:
                    core.notify.assert_called_with("system", "Could not play this file")
                elif result is None:
                    core.notify.assert_called_with("system", "Local player unavailable")
                assert media.apps.process is browser and media.guard is None and media.player is None
                assert not commands and not browser.terminate.called and paused
                launch.assert_not_awaited()
                control.assert_not_awaited()
            # Hold the launcher before it reaches Core. Returning Home
            # must not leave a queued start behind the dashboard.
            delay = tv.root / "delay"
            delay.touch()
            await tv.keys("Return")
            await tv.wait_for((tv.root / "waiting").exists)
            await core.handle("app.home", {}, True)
            await tv.wait_for(lambda: not selected(3))
            if layout == "dock":
                await wait_for_dock(tv)
            delay.unlink()
            await tv.wait_for(lambda: len(starts) > 3 or (tv.root / "withdrawn").exists())
            assert len(starts) == len(pauses) == 3, "Delayed local file started after Home"
            assert media.apps.process is browser and media.spotify_pid == browser.pid
            # A fresh Videos selection works after cancellation.
            if layout == "dock":
                await tv.keys("Down")
            await tv.keys("Return")
            await tv.wait_for(lambda: selected(0))
            original = highlighted_title(tv)
            assert original is not None
            await tv.keys("Return")
            await tv.wait_for(lambda: core.last_active == "mpv")
            movie = media.player
            assert len(starts) == 4 and starts[-1] == "00.mp4"
            assert media.held.process is browser and media.spotify_pid == 0
            # Remove the playing name while Home is covered. Even a
            # case-only rename must not transfer the old OK selection.
            await tv.wait_for(lambda: not selected(0))
            old = tv.root / "Videos" / "00.mp4"
            if layout == "dock":
                old.rename(old.with_suffix(".MP4"))
            else:
                old.unlink()
            movie.returncode = 0
            await tv.wait_for(lambda: media.spotify_pid == browser.pid and not media.lock.locked())

            def removal_visible():
                ppm = subprocess.check_output(["grim", "-t", "ppm", "-g",
                    "94,969 580x42", "-"], env=tv.env)
                return ppm.count(bytes.fromhex("c2eaff")) > 100 and highlighted_title(tv) is None

            await tv.wait_for(removal_visible)
            requests = tv.root / "requests"
            before = requests.read_bytes()
            await tv.keys("Return")
            assert requests.read_bytes() == before and len(starts) == len(pauses) == 4
            await tv.keys("Down")
            await tv.wait_for(lambda: selected(0))
            replacement = highlighted_title(tv)
            assert replacement is not None and replacement != original
            await tv.keys("Return")
            await tv.wait_for(lambda: core.last_active == "mpv")
            movie = media.player
            assert len(starts) == 5 and starts[-1] == ("00.MP4" if layout == "dock" else "01.mp4")
            # Home terminates only the new foreground player.
            await core.handle("app.home", {}, True)
            movie.terminate.assert_called_once_with()
            movie.wait.assert_awaited_once()
            assert media.player is None and media.apps.process is browser
            assert media.spotify_pid == browser.pid and media.guard is None
            assert moves == [True, False] * 5 and len(pauses) == 5
            launch.assert_not_awaited()
            assert not commands and not browser.terminate.called
            control.assert_not_awaited()
            print(layout, "folder browsing, failed and normal exits, paused Spotify and file focus passed")
        finally:
            poll.cancel()
            await asyncio.gather(poll, return_exceptions=True)
            await media.home()
            await runner.cleanup()
            bus.disconnect()


if sys.argv[1:] == ["--pointer"]:
    run(pointer)
elif sys.argv[1:] == ["--continuity"]:
    for layout in ("classic", "dock"):
        run(lambda tv: continuity(tv, layout), replies=None)
else:
    run(library)
    run(reconnect)
    run(deep_focus)
    run(interruption, replies=DELAY + """
if [ "$1" = ha.status ]; then
    touch smart
    echo '{"url":"","entities":[]}'
    exit 0
fi
""")
