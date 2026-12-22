"""Private Sway, real Quickshell and synthetic remote input. No live Core."""
import asyncio
import struct
import subprocess

from visus_wayland import DASHBOARD, run


async def saver(tv):
    prefs = dict(homeLayout="dock", animations=False, wallpaper="solid", saver=0, timeout=0)
    await tv.event("snapshot", preferences=prefs, active="", spotifyPid=0)
    await tv.event("navigate", page="home")
    # A reset to the first tile would be invisible if we started there.
    await tv.keys("Right")

    def clock():
        # Both the clock and the dashboard move. Their solid corners differ.
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "60,60 4x4", "-"], env=tv.env)
        return ppm[-3:] == bytes.fromhex("050608")

    async def start():
        await tv.event("saver")
        await tv.wait_for(clock)

    async def awake():
        await tv.wait_for(lambda: not clock())
        await asyncio.sleep(.6)
        assert not tv.calls.read_text(), "Wake reached the selected app"
        await tv.keys("Return")
        await tv.expect("app.launch", {"id": "youtube"})

    # A local Smart Home shortcut can wake the TV while native keys
    # from the same burst are still arriving. The settings loader owns
    # focus before the canvas gets a chance to filter those keys.
    async def wake_into_settings():
        await start()
        marker = tv.calls.parent / "smart-loaded"
        marker.unlink(missing_ok=True)
        opening = asyncio.create_task(tv.event("smart-home"))
        await tv.wait_for(marker.exists)
        burst = await asyncio.create_subprocess_exec(
            "wtype", "-s", "60", *(["-k", "Escape", "-s", "95"] * 7), env=tv.env)
        assert await burst.wait() == 0
        await opening
        await tv.wait_for(lambda: not clock())
        await asyncio.sleep(.55)
        assert not tv.calls.read_text(), "Wake burst sent a command"
        await tv.keys("Return")  # Enter setup; not the Home tile underneath.
        assert not tv.calls.read_text(), "Wake dismissed Smart Home"
        ref = dict(id="setup", revision=1)
        await tv.event("overlay", layers={"overlay": dict(ref, type="picks", position="center",
                       focus=True, remainingMs=5000, components=[dict(kind="recommendation",
                       id="card", text="Fixture")])})
        await tv.expect("overlay.dismiss", ref)
        await tv.event("overlay", layers={})
        await tv.keys("Escape", "Escape", "Return")
        await tv.expect("app.launch", {"id": "youtube"})

    await wake_into_settings()

    await start()
    proc = await asyncio.create_subprocess_exec(
        "wtype", "-s", "90", *(["-k", "Return", "-s", "110"] * 8), env=tv.env)
    assert await proc.wait() == 0
    await awake()
    print("Repeated Return wake passed")

    async def command(*args):
        process = await asyncio.create_subprocess_exec(*args, env=tv.env, cwd=tv.calls.parent)
        assert await process.wait() == 0

    # Both the raw key route and the compositor's Home shortcut must
    # consume the first press without changing selection.
    for key in ("Home", "Escape", "BackSpace", "Right"):
        await start()
        await tv.keys(key)
        await awake()
    await start()
    await command("wtype", "-s", "90", "-P", "Return", "-s", "1400", "-p", "Return", "-s", "80")
    await awake()
    print("Native Home, Back, arrow and held OK passed")

    tv.env["VISUS_SHELL"] = str(DASHBOARD / "shell.qml")
    helper = ("bash", "-eu", str(DASHBOARD.parent / "wake-key.sh"))
    for key in ("home", "back", "menu", "ok"):
        await start()
        await command(*helper, key)
        await awake()
        # A fresh button after wake must still reach the normal command.
        await command(*helper, key)
        if key == "home":
            await tv.expect("app.home", {})
        else:
            await tv.expect("handset.press", {"button": key})
    await start()
    for _ in range(10):
        await command(*helper, "ok")
        await asyncio.sleep(.08)
    await awake()
    print("Direct compositor wake, normal forwarding and repeated G20S OK passed")

    # The first Dock icon is at (215, 865) at 1080p. A motion followed
    # immediately by a click must not activate it. Confirm the hit target.
    # Keep one virtual pointer attached. Short-lived wlrctl processes can
    # disappear before Qt has bound a pointer on a headless Wayland seat.
    reader, writer = await asyncio.open_unix_connection(tv.calls.parent / tv.env["WAYLAND_DISPLAY"])

    def request(obj, opcode, payload):
        writer.write(struct.pack("=II", obj, ((len(payload) + 8) << 16) | opcode) + payload)

    request(1, 1, struct.pack("=I", 2))  # wl_display.get_registry
    interface = b"zwlr_virtual_pointer_manager_v1\0"
    while True:
        obj, header = struct.unpack("=II", await asyncio.wait_for(reader.readexactly(8), 2))
        data = await reader.readexactly((header >> 16) - 8)
        if obj == 2 and data[8:8+len(interface)] == interface:
            request(2, 0, data[:8] + interface.ljust((len(interface) + 3) & ~3, b"\0") + struct.pack("=II", 1, 3))
            break
    request(3, 0, struct.pack("=II", 0, 4))  # create_virtual_pointer on default seat
    await writer.drain()
    await asyncio.sleep(.35)

    def move(x):
        request(4, 1, struct.pack("=IIIII", 1, x, 865, 1920, 1080))
        request(4, 4, b"")

    def click():
        for state in (1, 0):
            request(4, 2, struct.pack("=III", 2, 272, state))
            request(4, 4, b"")

    move(210)
    await asyncio.sleep(.2)
    for key in ("Escape", "Return"):
        await start()
        await tv.keys(key)
        await awake()
    await start()
    move(215)
    await tv.wait_for(lambda: not clock())
    click()
    await awake()
    await start()
    click()
    await awake()
    click()
    await asyncio.sleep(.35)
    await tv.expect("app.launch", {"id": "jellyfin"})
    writer.close()
    await writer.wait_closed()
    print("Pointer motion, burst click, direct click and subsequent activation passed")

    # In Classic the same shortcut is on a different row. A lost row
    # can open the local library without ever issuing a Core request.
    for layout in ("classic", "dock"):
        for animations in (False, True):
            await tv.event("preferences", preferences=dict(prefs, homeLayout=layout, animations=animations))
            await tv.event("navigate", page="home")
            if layout == "classic":
                await tv.keys("Down", "Right")
            else:
                # The last deliberate pointer click selected Jellyfin.
                await tv.keys("Left", "Right")
            await start()
            await tv.keys("Return", "Return")
            await awake()
            await start()
            await command(*helper, "back")
            await awake()
            await wake_into_settings()
    print("Non-default shortcut survived repeated OK and Back in Classic and Dock, motion off and on")
    assert "Binding loop" not in (tv.calls.parent / "log").read_text()


run(saver, """
if [ "$1" = ha.status ]; then
    echo '{"url":"","entities":[]}'
    touch smart-loaded
    exit 0
fi
""")
