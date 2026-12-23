"""Private Wayland session for keyboard-driven dashboard tests."""
import asyncio
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace

from visus_display import require_private


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = (ROOT / "machines/visus" if (ROOT / "machines/visus").exists() else ROOT / "visus") / "dashboard"


async def player(address, pid, commands=None):
    """Mock MPRIS on the disposable session bus, never the desktop bus."""
    from dbus_next import Message, MessageType, Variant
    from dbus_next.aio import MessageBus

    PLAYER = "org.mpris.MediaPlayer2.Player"
    PATH = "/org/mpris/MediaPlayer2"
    PROPS = "org.freedesktop.DBus.Properties"

    bus = await MessageBus(bus_address=address).connect()
    props = {
        "PlaybackStatus": Variant("s", "Playing"),
        "Position": Variant("x", 60_000_000),
        "Metadata": Variant("a{sv}", {"xesam:title": Variant("s", f"Test track {pid} " * 12),
                                     "mpris:length": Variant("x", 240_000_000)}),
        **{name: Variant("b", True) for name in ("CanControl", "CanPlay", "CanPause")},
    }

    def handle(msg):
        if msg.message_type != MessageType.METHOD_CALL:
            return
        if commands is not None and (msg.interface == PLAYER or
                                     (msg.interface == PROPS and msg.member == "Set")):
            commands.append(msg.member)
        if msg.interface != PROPS:
            return
        values = props if msg.body[0] == PLAYER else {"Identity": Variant("s", "Fixture")}
        if msg.member == "GetAll":
            return Message.new_method_return(msg, "a{sv}", [values])
        if msg.member == "Get" and msg.body[1] in values:
            return Message.new_method_return(msg, "v", [values[msg.body[1]]])

    bus.add_message_handler(handle)
    await bus.request_name(f"org.mpris.MediaPlayer2.chromium.instance{pid}")

    def controls(enabled, title=None, artist=None, status=None):
        changes = {k: Variant("b", enabled) for k in ("CanPlay", "CanPause", "CanGoPrevious", "CanGoNext")}
        if status:
            changes["PlaybackStatus"] = Variant("s", status)
        if title is not None:
            changes["Metadata"] = Variant("a{sv}", {"xesam:title": Variant("s", title)})
            if artist:
                changes["Metadata"].value["xesam:artist"] = Variant("as", [artist])
        props.update(changes)
        bus.send(Message.new_signal(PATH, PROPS, "PropertiesChanged", "sa{sv}as", [PLAYER, changes, []]))

    return bus, controls


async def session(root, stack, test, replies, *, kwin=False):
    require_private()
    env = dict(PATH=f"{root}:{os.environ['PATH']}", HOME=str(root), XDG_RUNTIME_DIR=str(root),
               WLR_BACKENDS="headless", WLR_RENDERER="pixman", QT_QPA_PLATFORM="wayland",
               QT_QUICK_BACKEND="software", DBUS_SYSTEM_BUS_ADDRESS=f"unix:path={root}/no-system",
               DBUS_SESSION_BUS_ADDRESS=f"unix:path={root}/bus", LANG="C.UTF-8")
    log = stack.enter_context((root / "log").open("w"))

    def start(*args):
        require_private()
        process = subprocess.Popen(args, cwd=root, env=env, stdout=log, stderr=log)
        stack.callback(process.wait)
        stack.callback(process.terminate)
        return process

    async def wait_for(check):
        for _ in range(100):
            if check():
                return
            await asyncio.sleep(.05)
        raise AssertionError(f"Timed out at {check.__name__}")

    for name, body in {
        "nmcli": "echo connected",
        "wpctl": "echo 'Volume: 0.63'",
        "hyprctl": "exit 1",
        "systemctl": "echo unexpected-power-action >> calls; exit 1",
        "visusctl": """if [ "$1" = watch ]; then
    echo ready >> watches
    exec cat events
fi
""" + (replies or "") + """
echo "$1 $2" >> calls""",
    }.items():
        file = root / name
        file.write_text("#!/bin/sh\n" + body + "\n")
        file.chmod(0o700)
    calls = root / "calls"
    calls.touch()
    os.mkfifo(root / "events")
    (root / "config").write_text("output * mode 1920x1080\nxwayland disable\n")
    bus_config = "--session"
    if kwin:
        # Chrome needs MPRIS, not desktop portals or a keyring. Omit
        # service activation directories on this disposable session bus.
        bus_config = "--config-file=" + str(root / "session.conf")
        (root / "session.conf").write_text("""<busconfig>
          <type>session</type><listen>unix:tmpdir=/tmp</listen>
          <policy context="default"><allow send_destination="*"/>
          <allow receive_sender="*"/><allow own="*"/></policy>
        </busconfig>""")
    start("dbus-daemon", bus_config, "--nofork", "--address=" + env["DBUS_SESSION_BUS_ADDRESS"])
    if kwin:
        # A virtual parent for nested Hyprland. The packaged Sway advertises
        # an older xdg_wm_base than Hyprland's Wayland backend requires.
        start("kwin_wayland", "--virtual", "--width", "1920", "--height", "1080", "-s", "wayland-1")
    else:
        start("sway", "-c", str(root / "config"))
    await wait_for(lambda: (root / "bus").exists() and any(p.is_socket() for p in root.glob("wayland-*")))
    env["WAYLAND_DISPLAY"] = next(p.name for p in root.glob("wayland-*") if p.is_socket())

    async def keys(*names):
        for name in names:
            proc = await asyncio.create_subprocess_exec("wtype", "-s", "90", "-k", name, "-s", "100", env=env)
            assert await proc.wait() == 0
        await asyncio.sleep(.15)

    if replies is None:
        # The keyboard test provides its own Core and starts the dashboard
        # only after the private Unix socket is ready.
        await test(SimpleNamespace(env=env, root=root, keys=keys, wait_for=wait_for, start=start))
        return
    start("qs", "--path", str(DASHBOARD / "shell.qml"))
    await wait_for(lambda: (root / "watches").exists())

    def connect():
        return stack.enter_context((root / "events").open("w", buffering=1))

    events = connect()

    async def reconnect():
        nonlocal events
        watches = root / "watches"
        previous = watches.read_text().count("ready")
        events.close()
        await wait_for(lambda: watches.read_text().count("ready") > previous)
        events = connect()

    async def event(name, **fields):
        print(json.dumps(dict(event=name, **fields)), file=events)
        await asyncio.sleep(.35)

    async def expect(action, data):
        await wait_for(lambda: calls.stat().st_size)
        name, payload = calls.read_text().strip().split(" ", 1)
        assert (name, json.loads(payload)) == (action, data), "Unexpected dashboard command"
        calls.write_text("")

    await test(SimpleNamespace(env=env, calls=calls, event=event, keys=keys, expect=expect,
                               reconnect=reconnect, wait_for=wait_for, start=start, stack=stack))
    for line in (root / "log").read_text(errors="replace").splitlines():
        if any(panel + ".qml" in line for panel in ("AppSettings", "SmartHome", "Remote", "DeviceAccess")):
            assert not any(error in line for error in ("TypeError", "ReferenceError", "Binding loop")), \
                "Setup panel reported a QML error"


async def wait_for_dock(tv):
    # Core's watch pipe opens before the first snapshot has rendered.
    # Don't send keys to the temporary Classic layout on a busy compositor.
    def first_pin():
        frame = subprocess.check_output(["grim", "-t", "ppm", "-"], env=tv.env)
        _, dimensions, _, pixels = frame.split(b"\n", 3)
        width = int(dimensions.split()[0])
        scale = width // 1920
        top = 945 * scale * width * 3
        rail = pixels[top:top + 16 * scale * width * 3]
        return rail.count(bytes.fromhex("83f7d1")) > 250 * scale ** 2

    await tv.wait_for(first_pin)


def run(test, replies="", *, kwin=False):
    require_private()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        try:
            with ExitStack() as stack:
                asyncio.run(session(root, stack, test, replies, kwin=kwin))
        except Exception:
            # Child output may contain a private path or a setup payload.
            if (root / "log").exists():
                lines = (root / "log").read_bytes()
                for category in (b"TypeError", b"ReferenceError", b"Binding loop"):
                    if category in lines:
                        print(category.decode(), lines.count(category))
            raise
