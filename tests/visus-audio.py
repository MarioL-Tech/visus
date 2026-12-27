"""Render Audio with fictional outputs. Never load the PipeWire service."""
import asyncio
import json
import subprocess

from visus_wayland import DASHBOARD, run, virtual_pointer

# Replace the import in a private copy, not the output selection code.
# Accepting a preference does not change the reported system default.
FIXTURE = """
    QtObject {
        id: fake
        property var devices: ["Stereo jack", "HDMI " + "Long name ".repeat(24) + "Port 2",
            "HDMI " + "Long name ".repeat(24) + "Port 2", "Bluetooth", "", "Bluetooth",
            "Stereo B", "HDMI", "HDMI", "HDMI " + "Long name ".repeat(24) + "Port 2",
            ...[1,2].map(n => "HDMI " + "Display ".repeat(20) + n + " Monitor".repeat(20)),
            "Not ready", "output13", ...Array(26).fill("Headphones")].map((description, i) => ({
                name: i === 6 || i === 12 ? "output1" : i === 7 ? "" : i === 8 ? undefined :
                    ([3,5].includes(i) ? "bluez" : "output") + i,
                nickname: i === 3 ? "Bookcase" : i === 5 ? "Desk" : i === 1 ? "output1" : "",
                description, isSink:true, audio:i !== 12, isStream:false
            }))
        property var nodes: ({values: [devices[0], devices[1]]})
        property var defaultAudioSink: devices[0]
        property var preferredDefaultAudioSink: null
        property var attempts: []
        property int repeats: 0
        function record(node) {
            attempts.push(devices.indexOf(node))
            return node
        }
        function observe(seq) {
            const lines = []
            function visit(item) {
                if (!item.visible || !item.opacity) return
                if (item.text && item.textFormat === Text.PlainText) {
                    const p = item.mapToItem(content, 0, 0)
                    if (p.y > 130) lines.push([item.text, p.x, p.y, item.width, item.height,
                        item.truncated, item.elide === Text.ElideMiddle])
                }
                for (const child of item.children) visit(child)
            }
            visit(content)
            console.log("audio-"+seq, JSON.stringify([attempts, devices.indexOf(preferredDefaultAudioSink), repeats, lines]))
        }
    }
"""
EVENT = """
        if (e.event === "outputs") {
            fake.nodes = {values:e.nodes.map(i => fake.devices[i])}
            fake.defaultAudioSink = fake.devices[e.current] ?? null
            return
        }
        if (e.event === "check") { fake.observe(e.seq); return }
"""


async def check(tv):
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            dest = tv.root / "dashboard" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((DASHBOARD / name).read_bytes())
    shell = tv.root / "dashboard/shell.qml"
    source = shell.read_text().replace("import Quickshell.Services.Pipewire", "").replace("Pipewire.", "fake.")
    source = source.replace("LC_ALL=C exec wpctl get-volume @DEFAULT_AUDIO_SINK@", "echo Volume: 0.63")
    assert "Pipewire" not in source and "wpctl" not in source
    # Count even repeated assignments of the very same object.
    prefix = "fake.preferredDefaultAudioSink = "
    assert source.count(prefix) == 1
    value = source.split(prefix)[1].splitlines()[0]
    source = source.replace(prefix + value, prefix + "fake.record(" + value + ")")
    source = source.replace("Keys.onPressed: event => {", """Keys.onPressed: event => {
                if (event.isAutoRepeat && event.key === Qt.Key_Return) fake.repeats++""", 1)
    shell.write_text(source.replace("ShellRoot {", "ShellRoot {" + FIXTURE, 1)
                     .replace("function eventReceived(e) {", "function eventReceived(e) {" + EVENT, 1))
    socket, = tv.root.glob("sway-ipc.*.sock")
    subprocess.run(["swaymsg", "-s", str(socket), "output", "*", "mode", "1280x720"],
                   env=tv.env, check=True, stdout=subprocess.DEVNULL)
    for option, value in (("repeat_rate", "3"), ("repeat_delay", "350")):
        subprocess.run(["swaymsg", "-s", str(socket), "input", "*", option, value],
                       env=tv.env, check=True, stdout=subprocess.DEVNULL)
    tv.start("wtype", "-s", "180000")
    tv.start("qs", "--path", str(shell))
    await tv.wait_for(lambda: (tv.root / "watches").exists())
    seq = 0
    long = "HDMI " + "Long name " * 24 + "Port 2"

    def event(kind, **data):
        print(json.dumps(dict(event=kind, **data)), file=events, flush=True)

    def painted():
        # Check both rows on the small display while a change remains unconfirmed.
        frame = subprocess.check_output(["grim", "-t", "ppm", "-"], env=tv.env)
        _, dimensions, _, pixels = frame.split(b"\n", 3)
        assert dimensions == b"1280 720"
        def ink(x, y, width, color):
            return sum(pixels[(r*1280+x)*3:(r*1280+x+width)*3].count(bytes.fromhex(color))
                       for r in range(y, y+36))
        return (ink(60, 534, 210, "83f7d1") > 60 and ink(278, 534, 250, "f6f9ff") > 40 and
                ink(278, 578, 750, "f6f9ff") > 180 and ink(1060, 578, 164, "ffcc88") > 40)

    writes = []
    calls = tv.root / "calls"

    async def observe(*labels):
        nonlocal seq
        await asyncio.sleep(.15)
        seq += 1
        marker = f"audio-{seq} "
        event("check", seq=seq)
        log = tv.root / "log"
        await tv.wait_for(lambda: marker in log.read_text())
        output = log.read_text()
        for word in ("TypeError", "ReferenceError", "Binding loop", "Unable to assign", "Invalid Core event"):
            assert word not in output, (seq, word)
        attempts, actual, repeats, lines = json.loads(output.split(marker)[1].splitlines()[0])
        assert attempts == writes and actual == (writes[-1] if writes else -1), (seq, attempts, writes)
        texts = [row[0] for row in lines]
        assert all(t in texts for t in labels), (seq, labels, [t[:55] for t in texts])
        assert not any("output1" in t or "bluez" in t for t in texts)
        assert not calls.read_text()
        if "Back" in texts:
            bounds(lines, 1020)
        return repeats, lines

    def bounds(lines, bottom):
        for i, (text, x, y, w, h, clipped, middle) in enumerate(lines):
            assert x >= 80 and x+w <= 1840 and y+h < bottom and w > 0 and h > 0, text[:40]
            assert not clipped or (middle and len(text) > 100), text[:40]
            for other, a, b, c, d, *_ in lines[:i]:
                assert x+w <= a or a+c <= x or y+h <= b or b+d <= y, (text[:40], other[:40])

    async def expect(current, request=None, status=None):
        _, lines = await observe()
        lines = [line for line in lines if 770 < line[2] < 960]
        wanted = ["System default", current]
        if request:
            wanted += ["Last request", request, status]
        assert sorted(row[0] for row in lines) == sorted(wanted), (seq, [row[0][:28] for row in lines])
        bounds(lines, 960)
        assert all(row[5] == row[0].endswith(long) for row in lines)

    def outputs(nodes, current=0):
        event("outputs", nodes=nodes, current=current)

    async def enter(nodes, size=100):
        outputs(nodes)
        event("snapshot", preferences=dict(textSize=size, animations=False, wallpaper="solid", saver=0, timeout=0))
        event("navigate", page="audio")
        await asyncio.sleep(.35)
        await tv.keys("Down", "Right")

    async def hold():
        return await asyncio.create_subprocess_exec("wtype", "-s", "100", "-P", "Return",
                                                   "-s", "1600", "-p", "Return", env=tv.env)

    writer, move, click = await virtual_pointer(tv.root, tv.env)

    async def pointer(down, y=520, x=920):
        if down:
            move(x, y)
            await asyncio.sleep(.15)
        click(states=(int(down),))
        await writer.drain()
        await asyncio.sleep(.2)

    stereo = "A   ·   Stereo jack"
    first, second = ("B   ·   " + long, "C   ·   " + long)
    with (tv.root / "events").open("w") as events:
        await enter([0, 1, 2])
        await tv.keys("Return")
        await observe("Choose HDMI", "Back", "B", "C", "Same name · physical connection unknown")
        await tv.keys("Return")  # Back, not a preselected device.
        await observe("Audio", "2 listed")
        await tv.keys("Return", "Down", "Down")
        outputs([2, 1, 0], 1)
        await observe("OK to request", first)
        outputs([2, 1, 0])
        n, _ = await observe("OK to request", stereo)
        proc = await hold()
        assert await proc.wait() == 0
        writes.append(2)
        assert (await observe("Audio"))[0] > n
        await expect(stereo, second, "Not current")
        await asyncio.sleep(3.6)  # Outlast the dashboard toast even on a refused change.
        await expect(stereo, second, "Not current")
        await tv.wait_for(painted)
        outputs([0, 1, 2], 2)
        await expect(second, second, "Now default")
        outputs([0, 1, 2], 1)
        for size in (80, 90, 100):
            event("snapshot", preferences=dict(textSize=size, animations=False, wallpaper="solid", saver=0, timeout=0))
            await expect(first, second, "Not current")

        # A namesake is a different object, even if the original later returns.
        await tv.keys("Return", "Down", "Down")
        outputs([0, 1, 9], 9)
        await observe("Choose HDMI", "C", "Unavailable")
        await tv.keys("Return")
        outputs([0, 1, 2], 2)
        await tv.keys("Return")
        await observe("Choose HDMI", "C", "Unavailable")
        await tv.keys("Escape")
        await expect("E   ·   " + long, second, "Unavailable")
        outputs([], -1)
        await tv.keys("Return")
        await observe("No match · HDMI")
        await expect("No default output", second, "Unavailable")
        await tv.keys("Escape", "Return", "Down", "Right", "Return")
        await expect("No default output", "HDMI", "No match")
        outputs([0, 1])
        await tv.keys("Return")
        writes.append(1)
        await expect(stereo, first, "Not current")

        # Stereo B shares the selected HDMI name, but isn't in the HDMI list.
        outputs([0, 1, 2])
        await tv.keys("Return", "Down")
        await observe("Choose HDMI", "B", "Last request")
        outputs([0, 1, 2, 6], 1)
        _, lines = await observe("Ambiguous", first)
        assert sum(t == "Ambiguous" for t, *_ in lines) == 2  # row and Last request
        await tv.keys("Return")
        outputs([0, 1, 2], 1)
        await tv.keys("Return")
        await observe("Choose HDMI", "Ambiguous")
        await tv.keys("Escape", "Return", "Down", "Return")
        await observe("Choose HDMI", "Ambiguous")
        await tv.keys("Escape")
        await expect(first, first, "Ambiguous")
        for idx in (1, 7, 8):
            outputs([0, idx])
            await tv.keys("Return")
            await observe("Cannot distinguish this output · No request")

        # An opening hold cannot turn into a single-match preference.
        await enter([0, 1, 2])
        n, _ = await observe("2 listed")
        proc = await hold()
        await asyncio.sleep(.6)
        await observe("Choose HDMI", "Back")
        outputs([0, 1])
        assert await proc.wait() == 0
        assert (await observe("Choose HDMI", "Unavailable"))[0] > n
        await tv.keys("Home")
        await tv.wait_for(lambda: calls.stat().st_size)
        assert calls.read_text().splitlines() == ["app.home {}"]
        calls.write_text("")
        await observe("Audio")
        event("navigate", page="home")

        # A fresh pointer click may choose a row directly. A stale release
        # must not request anything, even after reorder and restoration.
        await enter([0, 1, 2])
        await pointer(True, 665)  # HDMI tile
        outputs([0, 1])
        await pointer(False)
        await observe("Audio")
        outputs([0, 1, 2])
        await pointer(True, 665)
        await pointer(False)
        # The tile-press removal retired C, so its replacement gets D.
        await observe("Choose HDMI", "Back", "D")
        for change in ("reorder", "focus"):
            await pointer(True)
            if change == "reorder":
                outputs([0, 2, 1])
                await observe("Choose HDMI")
                outputs([0, 1, 2])
            else:
                prompt = dict(id="prompt", revision=1, type="confirmation", focus=True,
                              remainingMs=5000, components=[], text="Continue?")
                event("overlay", layers=dict(overlay=prompt))
                await observe("Audio")
                event("overlay", layers=dict(overlay=None))
            await pointer(False)
            await observe("Audio" if change == "focus" else "Choose HDMI")
        await tv.keys("Return")
        await pointer(True)
        await observe("Choose HDMI", "D")
        await pointer(False)
        writes.append(2)
        await expect(stereo, "D   ·   " + long, "Not current")

        await enter([0, 1, 2, 3, 5], 90)
        await tv.keys("Right", "Return", "Down", "Down")
        outputs([5, 3, 0, 2, 1])
        await observe("Choose Bluetooth", "D", "E", "Desk", "Bookcase")
        await tv.keys("Return")
        writes.append(5)
        await expect(stereo, "E   ·   Bluetooth", "Not current")
        await tv.keys("Left", "Left", "Return")
        await pointer(True, 215, 1500)  # List down arrow, not a row.
        await pointer(False)
        await observe("1 of 5")
        await tv.keys(*(["Down"] * 4))
        await observe("Choose output", "E", "5 of 5")
        await tv.keys("Up", "Up", "Return")
        writes.append(2)
        await expect(stereo, second, "Not current")
        outputs([0, 3])
        await tv.keys("Right", "Right", "Return")
        writes.append(3)
        outputs([0, 3], 3)
        await expect("D   ·   Bluetooth", "D   ·   Bluetooth", "Now default")
        outputs([0])
        await tv.keys("Left", "Left", "Return")
        writes.append(0)
        await expect(stereo, stereo, "Now default")
        await tv.keys("Escape", "Return")
        await expect(stereo)
        outputs([4], 4)
        await expect("B   ·   Unnamed output")

        await enter([0, 10, 11], 80)
        await tv.keys("Return", "Down")
        _, lines = await observe("B", "C")
        hints = [row for row in lines if row[0].startswith("Name detail:")]
        assert len(hints) == 2 and hints[0][0] != hints[1][0] and not any(row[5] for row in hints)
        assert sum(row[5] and row[6] for row in lines) == 2
        await tv.keys("Escape")
        await expect(stereo)

        # A sink without an audio interface isn't selectable. Its name
        # can still collide; losing it must not automatically clear the veto.
        await enter([0, 1, 2])
        await tv.keys("Return", "Down")
        outputs([0, 1, 2, 12])
        await observe("Ambiguous", "B")
        outputs([0, 1, 2])
        await tv.keys("Return")
        await observe("Choose HDMI", "Ambiguous")
        await tv.keys("Escape")

        # Never show a backend name as the description. Retiring a full
        # alphabet must not wrap or steal either letter from another output.
        await enter(list(range(14, 40)))
        outputs([13, 0], 13)
        await tv.keys("Left", "Return")
        await observe("Choose output", "AA", "AB", "AA   ·   Unnamed output")
        await tv.keys("Escape")
        await expect("AA   ·   Unnamed output")
    writer.close()
    print("Audio: guarded choices, focus, repeats, collisions, separate defaults and requests passed", writes)


run(check, replies=None)
