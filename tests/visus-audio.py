"""Render Audio with fictional outputs. Never load the PipeWire service."""
import asyncio
import json
import subprocess

from visus_wayland import DASHBOARD, run

# Replace the import in a private copy, not the output selection code.
# Accepting a preference does not change the reported system default.
FIXTURE = """
    QtObject {
        id: fake
        property var devices: ["Stereo jack", "HDMI " + "Long name ".repeat(24) + "Port 2",
            "HDMI " + "Long name ".repeat(24) + "Port 2", "Bluetooth", ""].map((description, i) => ({
                name: i === 3 ? "bluez" : "output"+i, description, isSink:true, audio:true, isStream:false
            }))
        property var nodes: ({values: [devices[0], devices[1]]})
        property var defaultAudioSink: devices[0]
        property var preferredDefaultAudioSink: null
        function observe(seq) {
            const lines = []
            function visit(item) {
                if (!item.visible || !item.opacity) return
                if (item.text && item.textFormat === Text.PlainText) {
                    const p = item.mapToItem(content, 0, 0)
                    if (p.y > 770) lines.push([item.text, p.x, p.y, item.width, item.height,
                        item.truncated, item.elide === Text.ElideMiddle])
                }
                for (const child of item.children) visit(child)
            }
            visit(content)
            console.log("audio-"+seq, JSON.stringify([devices.indexOf(preferredDefaultAudioSink), lines]))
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
    assert "Pipewire" not in source
    shell.write_text(source.replace("ShellRoot {", "ShellRoot {" + FIXTURE, 1)
                     .replace("function eventReceived(e) {", "function eventReceived(e) {" + EVENT, 1))
    socket, = tv.root.glob("sway-ipc.*.sock")
    subprocess.run(["swaymsg", "-s", str(socket), "output", "*", "mode", "1280x720"],
                   env=tv.env, check=True, stdout=subprocess.DEVNULL)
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

    async def expect(current, preferred, request=None, status=None):
        nonlocal seq
        seq += 1
        marker = f"audio-{seq} "
        event("check", seq=seq)
        log = tv.root / "log"
        await tv.wait_for(lambda: marker in log.read_text())
        output = log.read_text()
        assert not any(word in output for word in ("TypeError", "ReferenceError", "Binding loop"))
        actual, lines = json.loads(output.split(marker)[1].splitlines()[0])
        assert actual == preferred, (seq, actual)
        wanted = ["System default", current]
        if request:
            wanted += ["Last request", request, status]
        assert sorted(row[0] for row in lines) == sorted(wanted), (seq, [row[0][:28] for row in lines])
        for i, (text, x, y, w, h, clipped, middle) in enumerate(lines):
            assert x >= 80 and x+w <= 1840 and y+h < 960 and w > 0 and h > 0
            assert clipped == (text == long) and (not clipped or middle)
            for _, a, b, c, d, *_ in lines[:i]:
                assert x+w <= a or a+c <= x or y+h <= b or b+d <= y, "Overlapping labels"

    with (tv.root / "events").open("w") as events:
        event("snapshot", preferences=dict(textSize=100, animations=False, wallpaper="solid", saver=0))
        event("navigate", page="audio")
        await asyncio.sleep(.35)
        await expect("Stereo jack", -1)
        await tv.keys("Down", "Return")
        await expect("Stereo jack", 1, long, "Not current")
        await asyncio.sleep(3.6)  # Outlast the dashboard toast even on a refused change.
        await expect("Stereo jack", 1, long, "Not current")
        await tv.wait_for(painted)
        event("outputs", nodes=[0, 1], current=1)
        await expect(long, 1, long, "Now default")
        event("outputs", nodes=[0, 1, 2], current=2)
        for size in (80, 90, 100):
            event("snapshot", preferences=dict(textSize=size, animations=False, wallpaper="solid", saver=0))
            await expect(long, 1, long, "Not current")
        # A namesake is a different output, not proof the request succeeded.
        event("outputs", nodes=[0, 2], current=2)
        await expect(long, 1, long, "Unavailable")
        event("outputs", nodes=[], current=-1)
        await expect("No default output", 1, long, "Unavailable")
        await tv.keys("Right", "Return")
        await expect("No default output", 1, "HDMI", "No match")
        event("outputs", nodes=[0, 2, 3], current=0)
        await tv.keys("Return")
        await expect("Stereo jack", 2, long, "Not current")
        await tv.keys("Right", "Return")
        await expect("Stereo jack", 3, "Bluetooth", "Not current")
        event("outputs", nodes=[0, 2, 3], current=3)
        await expect("Bluetooth", 3, "Bluetooth", "Now default")
        await tv.keys("Escape", "Return")
        await expect("Bluetooth", 3)
        event("outputs", nodes=[4], current=4)
        await expect("Unnamed output", 3)
    print("Audio: persistent default and separate requests, loss, same name, no match and return passed")


run(check, replies=None)
