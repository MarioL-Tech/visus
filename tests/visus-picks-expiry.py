"""Guarded private Sway, fictional watch and injected Picks time. No system sleep."""
import asyncio
import json
import sys

from visus_wayland import DASHBOARD, run, virtual_pointer


# In the disposable dashboard only, jump just before an input check so that
# the timer cannot win the race. Observe state, not the contents of the cards.
OBSERVE = """
    property real sample: 10000
    property int step: 0
    function inputCurrent() {
        if (step > 0 && --step === 0) sample = lease.until
        return livePicks()
    }
    function inspect(seq) {
        console.log("fixture-" + seq, JSON.stringify([current?.id ?? "", current?.revision ?? 0,
            picks.details, picks.more, picks.cards.length, lease?.until ?? 0,
            Number.isSafeInteger(picksClock?.nowMs()) && picksClock.nowMs() >= 0]))
    }
"""
INJECT = """
        if (e.sample !== undefined) overlays.sample = e.sample
        if (e.step !== undefined) overlays.step = e.step
        if (e.inspect) { overlays.inspect(e.inspect); return }
"""


async def check(tv):
    present = "--absent" not in sys.argv
    assert present == ("VISUS_PICKS_CLOCK" in tv.env)
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            dest = tv.root / "dashboard" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((DASHBOARD / name).read_bytes())
    shell = tv.root / "dashboard/shell.qml"
    shell.write_text(shell.read_text().replace("function eventReceived(e) {", "function eventReceived(e) {" + INJECT))
    osd = shell.with_name("Overlays.qml")
    source = osd.read_text()
    assert source.count("picksClock?.nowMs() ?? -1") == 2
    source = source.replace("picksClock?.nowMs() ?? -1", "picksClock ? sample : -1")
    source = source.replace("acceptsInput: () => osd.livePicks()", "acceptsInput: () => osd.inputCurrent()")
    osd.write_text(source.replace("id: osd", "id: osd" + OBSERVE, 1))
    tv.start("wtype", "-s", "60000")
    tv.start("qs", "--path", str(shell))
    await tv.wait_for(lambda: (tv.root / "watches").exists())
    log = tv.root / "log"
    calls = tv.root / "calls"
    seq = 0

    def send(**data):
        print(json.dumps({"event": "overlay", **data}), file=events, flush=True)

    async def expect(identifier="", revision=0, *, details=False, more=False, until=None):
        nonlocal seq
        seq += 1
        mark = "fixture-" + str(seq) + " "
        send(inspect=seq)
        await tv.wait_for(lambda: mark in log.read_text())
        view = json.loads(log.read_text().split(mark)[1].splitlines()[0])
        assert view[:5] == [identifier, revision, details, more, int(revision > 0)], (seq, view, calls.stat().st_size)
        assert view[6] == present and (until is None or view[5] == until), (seq, view)

    def row(identifier, until, revision=1):
        layer = dict(id=identifier, revision=revision, type="picks", position="center", focus=True,
                     duration=30000, remainingMs=30000, components=[
                         dict(id="film", kind="recommendation", text="Paper Sky", reason="A comedy."),
                         dict(id="more", kind="button", text="More")])
        return dict(overlay=layer, picksUntilBootMs=until)

    def clear(identifier, revision):
        send(layers=dict(overlay=None, retiredPicks=dict(id=identifier, revision=revision)))

    async def selected(identifier, component):
        await tv.wait_for(lambda: calls.stat().st_size)
        name, payload = calls.read_text().strip().split(" ", 1)
        assert name == "overlay.event" and json.loads(payload) == dict(id=identifier, revision=1, component=component)
        calls.write_text("")

    def connect():
        return (tv.root / "events").open("w")

    with connect() as events:
        send(event="snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0, timeout=0), active="")
        await asyncio.sleep(.4)
        send(layers=dict(overlay=row("old", 40000)["overlay"]))
        await expect()
        for bad in (None, "40000", True, 40000.5, 40001, 10000):
            send(layers=row("invalid", bad))
            await expect()
        send(layers=row("a", 40000))
        if not present:
            await expect()
            send(layers=dict(overlay=dict(id="plain", revision=1, type="confirmation",
                 focus=True, remainingMs=2000, components=[], text="Continue?")))
            await asyncio.sleep(.35)
            await tv.keys("Escape")
            await tv.wait_for(lambda: calls.stat().st_size)
            assert calls.read_text().startswith("overlay.dismiss ")
            print("Missing clock refused Picks only; ordinary confirmation dismissed")
            return
        await expect("a", 1, until=40000)
        await asyncio.sleep(.35)
        await tv.keys("Return")
        await expect("a", 1, details=True)
        await selected("a", "film")
        send(sample=20125, layers=row("a", 40000))
        await expect("a", 1, details=True, until=40000)
        send(sample=39900)
        await expect("a", 1, details=True, until=40000)
    await tv.wait_for(lambda: (tv.root / "watches").read_text().count("ready") == 2)
    with connect() as events:
        await expect()
        send(event="snapshot", layers=row("a", 40000))
        await expect("a", 1, until=40000)
        await asyncio.sleep(.35)
        await tv.keys("Return")
        await selected("a", "film")
        await expect("a", 1, details=True)
        send(sample=40000)
        await asyncio.sleep(.2)
        await expect()
        send(layers=row("a", 40000))
        send(layers=row("a", 69000))
        await expect()
        send(layers=row("b", 70000))
        send(layers=row("a", 40000))
        clear("a", 1)
        await expect("b", 1)
        send(sample=40500, layers=row("b", 70500, 2))
        clear("b", 1)
        await expect("b", 2)
        await asyncio.sleep(.35)
        await tv.keys("Return")
        await expect("b", 2, details=True)
        await tv.wait_for(lambda: calls.stat().st_size)
        assert json.loads(calls.read_text().split(" ", 1)[1]) == dict(id="b", revision=2, component="film")
        calls.write_text("")
        clear("b", 2)
        await expect()
        send(layers=row("b", 70500, 2))
        await expect()
        send(layers=row("c", 70500))
        send(layers=dict(overlay=None))
        await expect()
        send(layers=row("lost", 70500))
        send(sample=-1)
        await asyncio.sleep(.2)
        await expect()
        send(sample=41000, layers=row("lost", 70500))
        await expect()
        send(layers=row("sleep", 71000))
        await expect("sleep", 1)
        send(sample=72125, layers=row("sleep", 71000))
        await expect()

        writer, move, click = await virtual_pointer(tv.root, tv.env)
        for pointer in (False, True):
            for more in (False, True):
                for late in (False, True):
                    identifier = "case" + str(seq)
                    send(layers=row(identifier, 102125))
                    await expect(identifier, 1)
                    await asyncio.sleep(.35)
                    if more and not pointer:
                        await tv.keys("Down")
                        await expect(identifier, 1, more=True)
                    if late:
                        send(step=2 if pointer else 1)
                        await expect(identifier, 1, more=more and not pointer)
                    if pointer:
                        move(960, 884 if more else 460)
                        await asyncio.sleep(.2)
                        click()
                        await asyncio.sleep(.3)
                    else:
                        await tv.keys("Return")
                    if late:
                        await expect()
                        assert not calls.read_text(), "Expired input passed through"
                        send(sample=72125)
                    else:
                        await expect(identifier, 1, details=not more, more=more and not pointer)
                        await selected(identifier, "more" if more else "film")
                        clear(identifier, 1)
        writer.close()
        await writer.wait_closed()
        assert not any(x in log.read_text() for x in ("TypeError", "ReferenceError", "Invalid Core event"))
        print("Picks elapsed time, reconnect, retirement, Details and key/pointer cutoff passed")


run(check, None)
