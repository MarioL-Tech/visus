"""Visus G20S receiver. Standalone check and one-shot local confirmation."""
import array
from contextlib import ExitStack
import fcntl
import grp
import os
from pathlib import Path
import re
import select
import socket
import stat
import sys
import struct
import time

# Linux input.h on the x86-64 NUC. No character keys, scan codes or motion.
EV_KEY = 1
BUTTONS = {28: "KEY_ENTER", 96: "KEY_KPENTER", 272: "BTN_LEFT", 352: "KEY_OK", 353: "KEY_SELECT"}
EVENT = struct.Struct("@llHHi")


def receiver_nodes(sysfs):
    receivers = {}
    for link in (sysfs / "class/input").glob("event*"):
        if not re.fullmatch(r"event[0-9]+", link.name):
            continue
        node = link.resolve(strict=True)
        # On the NUC a physical USB controller sits below a PCI root.
        # Reject virtual input and platform USB/IP controllers even if
        # their advertised bus and product numbers match.
        if not node.is_relative_to(sysfs / "devices"):
            continue
        if not re.fullmatch(r"pci[0-9a-f]{4}:[0-9a-f]{2}", node.relative_to(sysfs / "devices").parts[0]):
            continue
        for parent in node.parents:
            if (parent / "subsystem").resolve() != sysfs / "bus/usb":
                continue
            if (parent / "bInterfaceNumber").is_file():
                interface = parent
                usb = interface.parent
                if (usb / "subsystem").resolve() != sysfs / "bus/usb":
                    break
                expected = {"idVendor": "4842", "idProduct": "0001", "manufacturer": "HAOBO Technology"}
                if all((usb / key).is_file() and (usb / key).read_text().strip() == value
                       for key, value in expected.items()):
                    number = int((interface / "bInterfaceNumber").read_text(), 16)
                    receivers.setdefault(usb, []).append((node, number))
            break
    if len(receivers) != 1:
        raise ValueError("Expected exactly one HAOBO 4842:0001 USB receiver")
    return next(iter(receivers.values()))


def mask(fd, kind, codes):
    bits = array.array("B", bytes(96))
    for code in codes:
        bits[code // 8] |= 1 << (code % 8)
    # EVIOCSMASK only filters events delivered to this file descriptor.
    fcntl.ioctl(fd, 0x40104593, struct.pack("@IIQ", kind, len(bits), bits.buffer_info()[0]))


def prepare(fd, node, codes=BUTTONS):
    info = os.fstat(fd)
    if not stat.S_ISCHR(info.st_mode) or os.major(info.st_rdev) != 13:
        raise ValueError("Not a Linux input node")
    if Path(f"/sys/dev/char/13:{os.minor(info.st_rdev)}").resolve(strict=True) != node:
        raise ValueError("Input device changed")
    identity = fcntl.ioctl(fd, 0x80084502, bytes(8))  # EVIOCGID
    if struct.unpack("@HHHH", identity)[:3] != (3, 0x4842, 1):
        raise ValueError("Unexpected USB input identity")
    mask(fd, 0, [EV_KEY])
    mask(fd, EV_KEY, codes)
    fcntl.ioctl(fd, 0x400445A0, struct.pack("@i", time.CLOCK_MONOTONIC))
    # Ignore any input queued before the filters were installed.
    for _ in range(16):
        try:
            if not os.read(fd, EVENT.size * 64):
                raise ValueError("Disconnected")
        except BlockingIOError:
            return
    raise ValueError("Receiver busy")


def observe(data, interface, held, results, start_us, end_us):
    for sec, usec, kind, code, value in EVENT.iter_unpack(data):
        if kind == 0 and code == 3:  # SYN_DROPPED
            raise ValueError("Input overflow")
        if kind != EV_KEY or code not in BUTTONS:
            continue
        key = (interface, code)
        now = sec * 1000000 + usec
        # An earlier interface may already have queued keys while the
        # remaining interfaces were being opened. Use kernel timestamps.
        if not start_us <= now < end_us:
            continue
        if key in held and now < held[key][0]:
            raise ValueError("Invalid event order")
        if value == 1:
            if key in held:
                raise ValueError("Overlapping press")
            held[key] = [now, 0]
        elif value == 2 and key in held:
            held[key][1] += 1
        elif value == 0 and key in held:
            start, repeats = held.pop(key)
            results.append((interface, BUTTONS[code], (now - start) // 1000, repeats))


def main():
    if os.uname().machine != "x86_64":
        raise ValueError("Requires x86-64 Linux")
    with ExitStack() as stack:
        devices = {}
        for node, number in receiver_nodes(Path("/sys")):
            fd = os.open("/dev/input/" + node.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            prepare(fd, node)
            devices[fd] = f"USB interface {number:02x} / {node.name}"
        print("Ready for 15 seconds. Tap OK once, then hold OK for two seconds and release.", flush=True)
        start_us = time.monotonic_ns() // 1000
        end_us = start_us + 15_000_000
        held, results = {}, []
        while (remaining := end_us - time.monotonic_ns() // 1000) > 0:
            for fd in select.select(list(devices), [], [], remaining / 1_000_000)[0]:
                data = os.read(fd, EVENT.size * 64)
                if not data:
                    raise ValueError("Receiver disconnected")
                observe(data, devices[fd], held, results, start_us, end_us)
                if len(results) > 16:
                    raise ValueError("Too many presses")
    if held or not results:
        raise ValueError("Missing complete OK press and release")
    for interface, button, duration, repeats in results:
        print(f"{interface}  {button}  {duration} ms  repeats {repeats}")


KEY_SELECT = 353
SOCKET = "/run/visus-spotify-approval.sock"
PHONE_SOCKET = "/run/visus-phone-approval.sock"
SHARE_SOCKET = "/run/visus-share-approval.sock"
REVOKE_SOCKET = "/run/visus-revoke-approval.sock"
JELLYFIN_SOCKET = "/run/visus-jellyfin-approval.sock"
HA_SAVE_SOCKET = "/run/visus-ha-save-approval.sock"
HOLD_US = 2_000_000


def select_node():
    nodes = [node for node, interface in receiver_nodes(Path("/sys")) if interface == 2]
    if len(nodes) != 1:
        raise ValueError("Ambiguous interface")
    return nodes[0]


def check_access(fd, node):
    # Reject a writable TV seat ACL, alternate group or replaced node.
    info = os.fstat(fd)
    if (info.st_uid != 0 or info.st_gid != grp.getgrnam("input").gr_gid
            or info.st_mode & 0o007 or "system.posix_acl_access" in os.listxattr(fd)
            or not os.path.samestat(info, os.stat("/dev/input/" + node.name, follow_symlinks=False))):
        raise ValueError("Unsafe device access")


def boot_ns():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def save_window_open(began, boot):
    # BOOTTIME includes suspend. Take the monotonic samples outside
    # this interval, so ordinary sampling latency cannot look like sleep.
    # Compare durations, never evdev timestamps against BOOTTIME.
    elapsed = boot_ns() - boot
    return 0 <= elapsed < 17_000_000_000 and elapsed <= time.monotonic_ns() - began


def monitor(fd, channel, *, save=False):
    # One connection, one prompt. No supplied device, button, timestamp
    # or approval flag. Disconnect cancels the attempt.
    if save:
        began = time.monotonic_ns()
        boot = boot_ns()
        channel.settimeout(2)
    channel.sendall(b"ready\n")
    if save:
        # A acknowledges the prompt only. No earlier press counts, even
        # if its release or autorepeat arrives after this point.
        if channel.recv(2) != b"A" or boot_ns() - boot >= 2_000_000_000:
            return False
    start = time.monotonic_ns() // 1000
    deadline = start + 15_000_000
    pressed = None
    while (remaining := deadline - time.monotonic_ns() // 1000) > 0:
        readable = select.select([channel, fd], [], [], remaining / 1_000_000)[0]
        if channel in readable or fd not in readable:
            return False
        data = os.read(fd, EVENT.size * 64)
        if not data or len(data) % EVENT.size:
            return False
        # Reject the entire read on SYN_DROPPED, even if an otherwise
        # valid release precedes the overflow marker in this batch.
        if any(kind == 0 and code == 3 for _, _, kind, code, _ in EVENT.iter_unpack(data)):
            return False
        for sec, usec, kind, code, value in EVENT.iter_unpack(data):
            if kind != EV_KEY or code != KEY_SELECT:
                continue
            stamp = sec * 1_000_000 + usec
            now = time.monotonic_ns() // 1000
            if stamp < start or (save and stamp == start):
                continue
            if not stamp <= now < deadline or now - stamp > 500_000:
                return False
            if value == 1:
                if pressed is not None:
                    return False
                pressed = stamp
            elif value == 0 and pressed is not None:
                if HOLD_US <= stamp - pressed <= 6_000_000:
                    return not save or save_window_open(began, boot)
                pressed = None
            # Kernel autorepeat (2) never starts or extends a press.
    return False


def serve(channel, *, purpose):
    node = select_node()
    fd = os.open("/dev/input/" + node.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        # Only one Visus prompt may observe a hold. Advisory locking
        # leaves normal input delivery to the compositor untouched.
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_access(fd, node)
        prepare(fd, node, [KEY_SELECT])
        save = purpose == "ha-save"
        if monitor(fd, channel, save=save):
            check_access(fd, node)
            if select_node() == node:
                if save and select.select([channel], [], [], 0)[0]:
                    return  # late duplicate acknowledgement or disconnect
                channel.sendall((purpose + "\n").encode())
    finally:
        os.close(fd)


def save_prompt_ready(boot):
    # A stalled dashboard may never write or close stdin. Require one
    # fixed byte and EOF within the same two seconds, not two per read.
    fd = sys.stdin.fileno()
    for expected in (b"A", b""):
        remaining = 2_000_000_000 - (boot_ns() - boot)
        if remaining <= 0 or not select.select([fd], [], [], remaining / 1e9)[0]:
            return False
        if os.read(fd, 2) != expected:
            return False
    return boot_ns() - boot < 2_000_000_000


def request(purpose="spotify"):
    sockets = {"spotify": SOCKET, "phone": PHONE_SOCKET, "share": SHARE_SOCKET,
               "revoke": REVOKE_SOCKET, "jellyfin": JELLYFIN_SOCKET, "ha-save": HA_SAVE_SOCKET}
    with socket.socket(socket.AF_UNIX) as channel:
        if purpose == "ha-save":
            began = time.monotonic_ns()
            boot = boot_ns()
        channel.settimeout(2 if purpose == "ha-save" else 17)
        channel.connect(sockets[purpose])
        # A buffered readline could hide a premature result from the
        # socket check below. Save must leave every subsequent byte queued.
        with channel.makefile("rb", buffering=0 if purpose == "ha-save" else -1) as stream:
            if stream.readline(16) != b"ready\n":
                return False
            print("ready", flush=True)
            if purpose != "ha-save":
                return stream.readline(16) == (purpose + "\n").encode()
            if not save_prompt_ready(boot) or select.select([channel], [], [], 0)[0]:
                return False
            armed = time.monotonic_ns()
            channel.sendall(b"A")
            channel.settimeout(15)
            # Check the first byte, not the newline, EOF or process exit.
            if stream.read(1) != b"h" or time.monotonic_ns() - armed < HOLD_US * 1000:
                return False
            return (stream.readline(16) == b"a-save\n" and not stream.read(1)
                    and save_window_open(began, boot))


if __name__ == "__main__":
    try:
        if os.uname().machine != "x86_64":
            raise ValueError("Unsupported architecture")
        if sys.argv[1:] == ["--check"]:
            main()
        else:
            # Keep the original unsuffixed Spotify command names.
            if len(sys.argv) != 2:
                sys.exit(1)
            command = re.fullmatch(r"--(request|serve)(?:-(phone|share|revoke|jellyfin|ha-save))?", sys.argv[1])
            if not command:
                sys.exit(1)
            purpose = command[2] or "spotify"
            if command[1] == "request":
                sys.exit(0 if request(purpose) else 1)
            with socket.socket(fileno=0) as connection:
                serve(connection, purpose=purpose)
    except (OSError, ValueError, KeyError, struct.error) as error:
        if sys.argv[1:] == ["--check"]:
            raise SystemExit(f"Receiver check failed: {error}") from None
        sys.exit(1)
