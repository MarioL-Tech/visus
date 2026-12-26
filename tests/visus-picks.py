"""Exercise offline Ask AI and a one-shot broker stub with no model or library."""
import asyncio
import os
import re
import subprocess
import sys

from visus_wayland import DASHBOARD, picks_layers, run, virtual_pointer, wait_for_dock


async def picks(tv):
    def region(box):
        return subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)

    def pixels(box, color):
        # Alpha blending over the moving background can round down by 1–2.
        pattern = b"".join(b"[%c-%c]" % (c - 2, min(255, c + 1)) for c in bytes.fromhex(color))
        return len(re.findall(pattern, region(box)))

    # Compare broad colour signatures, not moving stars or text.
    def palette(box):
        data = region(box).split(b"\n", 3)[-1]
        return tuple(round(sum(data[c::3]) * 3 / len(data) / 10) for c in range(3))

    def mood(index):
        return pixels(f"{98 + index * 432},664 427x248", "83f7d1") > 900

    tv.start("wtype", "-s", "90000")
    for size in (100, 80):
        await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=size == 100,
                       wallpaper="solid", textSize=size, saver=0, timeout=0),
                       active="", spotifyPid=0, remoteEnabled=False)
        if size == 100:
            await wait_for_dock(tv)
        await tv.keys("Down", "Down", "Right", "Right", "Return")
        await tv.wait_for(lambda: mood(0))
        # The orbit moves without input; disabled animations must freeze it.
        await asyncio.sleep(.6)
        orbit = region("100,60 90x90")
        if size == 100:
            await tv.wait_for(lambda: orbit != region("100,60 90x90"))
        else:
            await asyncio.sleep(.5)
            assert orbit == region("100,60 90x90")
        scenes = set()
        rows = set()
        for i in range(4):
            if i:
                await tv.keys("Right")
            await tv.wait_for(lambda: mood(i))
            await asyncio.sleep(.45)
            scenes.add(palette("1250,170 450x340"))
            await tv.keys("Return")
            await tv.wait_for(lambda: pixels("210,255 360x500", "83f7d1") > 4000)
            await asyncio.sleep(.45)
            rows.add(palette("245,315 255x325"))
            await tv.keys("Right", "Return")
            await tv.wait_for(lambda: pixels("705,305 890x360", "112139") > 200000)
            await tv.keys("Escape")
            await tv.wait_for(lambda: pixels("590,255 360x500", "83f7d1") > 4000)
            await tv.keys("Escape")
            await tv.wait_for(lambda: mood(i))
        assert len(scenes) == 4, "Each mood needs its own backdrop"
        assert len(rows) == 4, "Each mood needs distinct film art"
        await tv.keys("Escape", "Return")
        await tv.wait_for(lambda: mood(0))
        # Back during the staggered entrance must not reopen the row later.
        await tv.keys("Return", "Escape")
        await asyncio.sleep(.65)
        assert mood(0)
        assert not tv.calls.read_text(), "Offline picks must not send requests or launch media"
        await tv.keys("Escape", "Escape")
        await tv.keys("Down", "Down", "Right", "Right", "Return")
        await tv.wait_for(lambda: mood(0))
        # A local broker can offer one extra action below the mood row.
        await tv.event("films", filmOffer="first")
        await tv.keys("Right", "Down")
        await tv.wait_for(lambda: pixels("122,955 310x52", "83f7d1") > 7000)
        assert not tv.calls.read_text()
        await tv.keys("Up", "Return")
        await tv.wait_for(lambda: pixels("210,255 360x500", "83f7d1") > 4000)
        assert not tv.calls.read_text(), "OK on a mood must still be offline"
        await tv.keys("Escape", "Down", "Return", "Return")
        await tv.expect("assistant.ask", {"id": "first", "mood": 1})
        await tv.keys("Escape")
        await tv.expect("assistant.withdraw", {"id": "first"})
        await tv.wait_for(lambda: mood(1))
        await tv.event("films", filmOffer="second")
        await tv.keys("Down", "Return")
        await tv.expect("assistant.ask", {"id": "second", "mood": 1})
        await tv.event("films", filmOffer="")
        await tv.wait_for(lambda: mood(1))
        # A lost broker must not leave the old Ask action focused or
        # replay the request. The same mood is still available offline.
        await tv.keys("Return")
        await tv.wait_for(lambda: pixels("210,255 360x500", "83f7d1") > 4000)
        await tv.keys("Return", "Escape", "Escape")
        await tv.wait_for(lambda: mood(1))
        assert not tv.calls.read_text(), "Relay loss retried the previous mood"
        await tv.event("films", filmOffer="expiring")
        await tv.keys("Down")
        await tv.wait_for(lambda: pixels("122,955 310x52", "83f7d1") > 7000)
        await tv.event("films", filmOffer="")
        await tv.wait_for(lambda: mood(1))
        if size == 80:
            # Disconnect the dashboard watch while an Ask is pending.
            # A fresh Core snapshot cannot authorize a replay.
            await tv.event("films", filmOffer="disconnect")
            await tv.keys("Down", "Return")
            await tv.expect("assistant.ask", {"id": "disconnect", "mood": 1})
            await tv.reconnect()
            await tv.expect("assistant.withdraw", {"id": "disconnect"})
            await tv.wait_for(lambda: mood(1))
            await tv.keys("Return")
            await tv.wait_for(lambda: pixels("210,255 360x500", "83f7d1") > 4000)
            await tv.event("snapshot", active="", spotifyPid=0, remoteEnabled=False)
            await tv.keys("Return", "Escape", "Escape")
            await tv.wait_for(lambda: mood(1))
            assert not tv.calls.read_text(), "Core reconnect replayed a film request"
        await tv.event("films", filmOffer="third")
        await tv.keys("Return")
        await tv.wait_for(lambda: pixels("210,255 360x500", "83f7d1") > 4000)
        assert not tv.calls.read_text(), "A replacement broker inherited the expired selection"
        await tv.keys("Escape")
        await tv.keys("Down", "Return")
        await tv.expect("assistant.ask", {"id": "third", "mood": 1})
        await tv.keys("Home")
        await tv.expect("assistant.withdraw", {"id": "third"})
    print("Ask AI: offline moods, details, broker opt-in, Back and Home cancellation passed")


async def ask_pointer(tv):
    """Press and release on the shared part of the Ask and Waiting buttons."""
    tv.start("wtype", "-s", "60000")
    await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=False,
                   wallpaper="solid", textSize=100, saver=0, timeout=0), active="", spotifyPid=0)
    await wait_for_dock(tv)
    await tv.keys("Down", "Down", "Right", "Right", "Return", "Right")
    writer, move, click = await virtual_pointer(tv.calls.parent, tv.env)

    def waiting():
        data = subprocess.check_output(["grim", "-t", "ppm", "-g", "500,961 120x40", "-"], env=tv.env)
        return data.count(bytes.fromhex("83f7d1")) > 1200

    async def offer(name):
        await tv.event("films", filmOffer=name)
        await tv.wait_for(lambda: not waiting())

    async def button(pressed):
        if pressed:
            move(235, 982)
            await asyncio.sleep(.2)
        click(states=(int(pressed),))
        await writer.drain()
        await asyncio.sleep(.2 if pressed else .5)

    async def fresh(name):
        await button(True)
        assert not tv.calls.read_text()
        await button(False)
        await tv.expect("assistant.ask", dict(id=name, mood=1))
        await tv.wait_for(waiting)
        await button(True)
        assert not tv.calls.read_text()
        await button(False)
        await tv.expect("assistant.withdraw", dict(id=name))

    async def discard():
        assert not tv.calls.read_text()
        await button(False)
        assert not tv.calls.read_text(), "Release acted on a changed Ask or Waiting button"

    await offer("control")
    await fresh("control")
    for start_waiting in (True, False):
        name = "waiting" if start_waiting else "available"
        await offer(name)
        if start_waiting:
            await tv.keys("Down", "Return")
            await tv.expect("assistant.ask", dict(id=name, mood=1))
            await tv.wait_for(waiting)
        await button(True)
        await offer(name + "-replacement")
        await discard()
        await fresh(name + "-replacement")

    # A focused layer takes the keyboard without hiding the home window.
    prompt = dict(id="prompt", revision=1, type="confirmation", focus=True,
                  remainingMs=5000, components=[], text="Continue?")
    for change in ("offer", "mood", "visibility", "focus", "shelf", "outside"):
        await offer(change)
        await button(True)
        if change == "offer":
            await offer("temporary")
            await offer(change)
        elif change == "mood":
            await tv.keys("Right", "Left")
        elif change == "visibility":
            await tv.event("active", active="mpv")
            await tv.event("active", active="")
        elif change == "focus":
            await tv.event("overlay", layers=dict(overlay=prompt))
            await tv.event("overlay", layers=dict(overlay=None))
        elif change == "shelf":
            await tv.keys("Return", "Escape")
        else:
            move(1050, 980)
            await asyncio.sleep(.2)
        await discard()
        await fresh(change)

    # A keyboard Ask while held must not turn release into a withdrawal.
    await offer("operation")
    await button(True)
    await tv.keys("Down", "Return")
    await tv.expect("assistant.ask", dict(id="operation", mood=1))
    await tv.wait_for(waiting)
    await discard()
    assert waiting()
    # Independent loss of control still withdraws exactly once.
    await button(True)
    await tv.event("overlay", layers=dict(overlay=prompt))
    await tv.expect("assistant.withdraw", {"id": "operation"})
    await tv.event("overlay", layers=dict(overlay=None))
    await offer("returned")
    await discard()
    await fresh("returned")
    writer.close()
    await writer.wait_closed()
    print("Ask pointer: replacement, restoration, independent withdrawal and fresh gestures passed")


DELAY_ASK = """
if [ "$1" = assistant.ask ]; then
    n=$(cat attempt)
    echo "$1 $2" >> calls
    read -r status < "release-$n" || exit 1
    touch "done-$n"
    exit "$status"
fi
"""


async def ask_ack(tv):
    """The button must describe this invocation, not the last matching ID."""
    root = tv.calls.parent
    tv.start("wtype", "-s", "60000")
    prefs = dict(homeLayout="dock", animations=False, wallpaper="solid", textSize=100, saver=0, timeout=0)
    await tv.event("snapshot", preferences=prefs, active="", spotifyPid=0)
    await wait_for_dock(tv)
    await tv.keys("Down", "Down", "Right", "Right", "Return", "Right")
    writer, move, click = await virtual_pointer(root, tv.env)

    def label():
        # Compare actual dark text on the mint button at the two stages.
        data = subprocess.check_output(["grim", "-t", "ppm", "-g", "190,961 960x40", "-"], env=tv.env)
        pixels = data.split(b"\n", 3)[3]
        if pixels.count(bytes.fromhex("83f7d1")) < 12000:
            return ()
        return tuple(m.start() for m in re.finditer(bytes.fromhex("101525"), pixels))

    async def begin(n, name):
        path = root / f"release-{n}"
        os.mkfifo(path)
        # Keep a reader while the dummy client starts; never block teardown.
        gate = tv.stack.enter_context(os.fdopen(os.open(path, os.O_RDWR | os.O_NONBLOCK), "w"))
        (root / "attempt").write_text(str(n))
        await tv.event("films", filmOffer=name)
        await tv.keys("Down", "Return")
        await tv.expect("assistant.ask", {"id": name, "mood": 1})
        await tv.wait_for(lambda: len(label()) > 300)
        return gate

    async def finish(n, gate, status=0):
        print(status, file=gate, flush=True)
        await tv.wait_for((root / f"done-{n}").exists)
        await asyncio.sleep(.35)

    first = await begin(1, "control")
    sending = label()
    await tv.keys("Return")
    assert label() == sending and not tv.calls.read_text()
    await finish(1, first)
    await tv.wait_for(lambda: label() != sending)
    waiting = label()
    assert len(waiting) > 300 and max(i % (960 * 3) for i in waiting) > max(i % (960 * 3) for i in sending)
    await tv.keys("Escape")
    await tv.expect("assistant.withdraw", {"id": "control"})

    # Back and pointer withdrawal both work before acknowledgement.
    back = await begin(2, "back")
    assert label() == sending
    await tv.keys("Escape")
    await tv.expect("assistant.withdraw", {"id": "back"})
    await finish(2, back)
    assert not label() and not tv.calls.read_text()
    pointer = await begin(3, "pointer")
    move(235, 982)
    await asyncio.sleep(.2)
    click()
    await writer.drain()
    await tv.expect("assistant.withdraw", {"id": "pointer"})
    await finish(3, pointer, 1)
    assert not label() and not tv.calls.read_text()

    # Even if the same offer reappears after a watch restart, its old
    # successful or failed client must not affect the new request.
    for n, status in ((4, 0), (6, 1)):
        old = await begin(n, "again")
        await tv.reconnect()
        await tv.expect("assistant.withdraw", {"id": "again"})
        await tv.event("snapshot", preferences=prefs, active="", spotifyPid=0, filmOffer="again")
        new = await begin(n + 1, "again")
        assert label() == sending
        await finish(n, old, status)
        assert label() == sending and not tv.calls.read_text()
        await finish(n + 1, new)
        await tv.wait_for(lambda: label() == waiting)
        await tv.keys("Escape")
        await tv.expect("assistant.withdraw", {"id": "again"})

    failed = await begin(8, "failure")
    await finish(8, failed, 1)
    await tv.expect("assistant.withdraw", {"id": "failure"})
    covered = await begin(9, "covered")
    await tv.event("active", active="mpv")
    await tv.expect("assistant.withdraw", {"id": "covered"})
    await tv.event("active", active="")
    await finish(9, covered)
    assert not label() and not tv.calls.read_text()

    # Acknowledgement changes the caption, not the withdrawal target.
    held = await begin(10, "held")
    move(235, 982)
    await asyncio.sleep(.2)
    click(states=(1,))
    await writer.drain()
    await asyncio.sleep(.2)
    assert label() == sending
    await finish(10, held)
    await tv.wait_for(lambda: label() == waiting)
    assert not tv.calls.read_text()
    click(states=(0,))
    await writer.drain()
    await tv.expect("assistant.withdraw", {"id": "held"})

    stopped = await begin(11, "stopped")
    await tv.event("films", filmOffer="", filmQuiet=True)
    await finish(11, stopped, 1)
    assert not label() and not tv.calls.read_text()
    writer.close()
    await writer.wait_closed()
    print("Ask acknowledgements: sending, withdrawal, focus, exact client and stale exits passed")


async def return_hint(tv):
    """Check the rendered footer and focus without a broker or owner."""
    sys.path.insert(0, str(DASHBOARD.parent / "core"))
    from overlays import assistant_row

    def crop(box):
        return subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env).split(b"\n", 3)[3]

    def focused(box):
        return crop(box).count(bytes.fromhex("83f7d1"))

    def footer():
        # Only the solid glyphs, not the artwork behind the text.
        return tuple(m.start() for m in re.finditer(bytes.fromhex("b7c8df"), crop("110,954 920x58")))

    async def ask(name):
        await tv.event("films", filmOffer=name)
        await tv.keys("Down", "Return")
        await tv.expect("assistant.ask", {"id": name, "mood": 1})
        await tv.wait_for(lambda: focused("500,961 120x40") > 1200)

    tv.start("wtype", "-s", "90000")
    await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=False,
                   wallpaper="solid", textSize=100, saver=0, timeout=0), active="", spotifyPid=0)
    await wait_for_dock(tv)
    await tv.keys("Down", "Down", "Right", "Right", "Return", "Right")
    await tv.wait_for(lambda: focused("530,664 427x248") > 900)
    idle = footer()
    assert len(idle) > 200

    await ask("back")
    await tv.keys("Escape")
    await tv.expect("assistant.withdraw", {"id": "back"})
    await tv.wait_for(lambda: footer() == idle)
    await ask("stop")
    await tv.event("films", filmOffer="", filmQuiet=True)
    assert footer() == idle

    await ask("loss")
    await tv.event("films", filmOffer="")  # older Core: no presentation flag
    ended = footer()
    assert len(ended) > 200 and ended != idle
    await tv.keys("Right")
    assert footer() == idle and focused("962,664 427x248") > 900
    await tv.keys("Left")
    await ask("timeout")
    await tv.event("films", filmOffer="", filmQuiet=False)
    assert footer() == ended
    await tv.wait_for(lambda: footer() == idle)

    await ask("withdrawn")
    await tv.event("films", filmOffer="")
    assert footer() == ended
    await tv.keys("Return")
    await tv.wait_for(lambda: focused("210,255 360x500") > 4000)
    await tv.keys("Escape")
    await tv.wait_for(lambda: footer() == idle)
    assert not tv.calls.read_text(), "Offline OK retried a request"

    await ask("old")
    await tv.event("films", filmOffer="")
    assert footer() == ended
    await ask("replacement")
    await asyncio.sleep(4.1)  # pass the previous hint's deadline
    assert focused("500,961 120x40") > 1200
    # Even an older Core clearing before Picks without a suppression
    # flag must not leave the return hint behind the focused row.
    await tv.event("films", filmOffer="")
    assert footer() == ended
    ref = dict(id="approved", revision=1)
    row = dict(assistant_row(dict(cards=[dict(title="Snow Moon", reason="A comedy.")])),
               **ref, remainingMs=30000)
    await tv.event("overlay", layers=picks_layers(row))
    await tv.wait_for(lambda: focused("780,255 360x500") > 4000)
    await tv.keys("Escape")
    await tv.expect("overlay.dismiss", ref)
    await tv.event("overlay", layers={"overlay": None})
    assert footer() == idle and not tv.calls.read_text()
    print("Ask AI footer: quiet Back/Stop, neutral loss, expiry, navigation, offline OK and fresh Picks passed")


async def external(tv):
    # Synthetic Core rows in the real dashboard. Never inspect a host display.
    sys.path.insert(0, str(DASHBOARD.parent / "core"))
    from overlays import assistant_row

    cards = [
        dict(title="Snow Moon", reason="A quiet comedy about a snowed-in observatory."),
        dict(title="Café Orbit", reason="Two old friends reopen a café on the Moon."),
        dict(title="A Map of Every River That Disappeared Beneath the City While We Were Looking for the Sea",
             reason="For a slower evening, follow two cartographers as they retrace a forgotten river. "
                    "The gentle pace leaves room for small discoveries, unexpected detours and the sound "
                    "of water under the streets."),
        dict(title="Echo <i> & Light", reason="A literal <b>sign</b> & a trail of light."),
    ]
    tv.start("wtype", "-s", "120000")
    socket, = tv.calls.parent.glob("sway-ipc.*.sock")

    def crop(x, y, w, h):
        left, top, width, height = (round(value * scale) for value in (x, y, w, h))
        box = f"{left},{top} {width}x{height}"
        return subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env).split(b"\n", 3)[3]

    def focused(i):
        # Compositing the animated layer rounds the mint border down by one.
        data = crop(start + i * 378 - 12, 255, 362, 490)
        return len(re.findall(rb"[\x82\x83][\xf6\xf7][\xd0\xd1]", data)) > 3800 * scale ** 2

    def detail():
        return crop(700, 260, 1000, 500).count(bytes.fromhex("112139")) > 290000 * scale ** 2

    for size, text, count, motion in [(1280, 80, 1, False), (1920, 90, 2, False),
                                       (3840, 100, 3, False), (1920, 100, 4, True)]:
        scale = size / 1920
        start = 960 - (count * 378 - 40) // 2
        subprocess.run(["swaymsg", "-s", str(socket), "output", "*", "mode", f"{size}x{size*9//16}"],
                       env=tv.env, check=True, stdout=subprocess.DEVNULL)
        await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=motion,
                       wallpaper="solid", textSize=text, saver=0, timeout=0), active="", spotifyPid=0)
        ref = dict(id="print" + str(count), revision=1)
        row = dict(assistant_row(dict(cards=cards[:count])), **ref, remainingMs=30000)
        await tv.event("overlay", layers=picks_layers(row))
        await tv.wait_for(lambda: focused(0))
        assert subprocess.check_output(["grim", "-t", "ppm", "-"], env=tv.env).split(b"\n", 2)[1] == \
            f"{size} {size*9//16}".encode()
        signatures = set()
        for i in range(count):
            if i:
                await tv.keys("Right")
                await tv.wait_for(lambda: focused(i))
            assert not tv.calls.read_text(), "Travel activated a recommendation"
            art = crop(start + i * 378 + 20, 302, 298, 140)
            signatures.add(tuple(round(sum(art[n::3]) * 3 / len(art) / 10) for n in range(3)))
            if not motion:
                await asyncio.sleep(.2)
                assert art == crop(start + i * 378 + 20, 302, 298, 140), "Reduced motion changed"
            await tv.keys("Return")
            await tv.expect("overlay.event", dict(ref, component=f"pick{i}"))
            await tv.wait_for(detail)
            await tv.keys("Escape")
            await tv.wait_for(lambda: focused(i) and not detail())
        assert len(signatures) == count
        await tv.keys("Escape")
        await tv.expect("overlay.dismiss", ref)
        await tv.event("overlay", layers={"overlay": None})
        print("External Picks passed", size, count)


if sys.argv[1:] == ["--ask-ack"]:
    run(ask_ack, replies=DELAY_ASK)
elif sys.argv[1:] == ["--ask-pointer"]:
    run(ask_pointer)
elif sys.argv[1:] == ["--return-hint"]:
    run(return_hint)
else:
    run(external if sys.argv[1:] == ["--external"] else picks)
