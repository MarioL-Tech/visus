"""Simulated sysfs and evdev only. Never open a real input device."""
from contextlib import redirect_stdout
import ctypes
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "machines/visus" if (root / "machines/visus").exists() else root / "visus"))
import visus_g20s as probe


class ReceiverTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "class/input").mkdir(parents=True)
        (self.root / "bus/usb").mkdir(parents=True)

    def device(self, event, port="1-1", interface=0, controller="pci0000:00"):
        usb = self.root / "devices" / controller / "usb1" / port
        link = usb / f"{port}:1.{interface}"
        node = link / "input/input1" / event
        node.mkdir(parents=True)
        for directory in (link, usb):
            if not (directory / "subsystem").exists():
                (directory / "subsystem").symlink_to(self.root / "bus/usb")
        for key, value in [("idVendor", "4842"), ("idProduct", "0001"), ("manufacturer", "HAOBO Technology")]:
            (usb / key).write_text(value + "\n")
        (link / "bInterfaceNumber").write_text(f"{interface:02x}")
        (self.root / "class/input" / event).symlink_to(node)
        return node

    def test_composite_receiver_and_virtual_impostors(self):
        self.device("event0", controller="virtual")
        self.device("event1", controller="platform")
        with self.assertRaises(ValueError):
            probe.receiver_nodes(self.root)
        keyboard = self.device("event2")
        mouse = self.device("event3", interface=2)
        self.assertCountEqual(probe.receiver_nodes(self.root), [(keyboard, 0), (mouse, 2)])
        self.device("event4", port="1-2")
        with self.assertRaises(ValueError):
            probe.receiver_nodes(self.root)

    def test_wrong_manufacturer_and_device_replacement(self):
        node = self.device("event5")
        (node.parents[3] / "manufacturer").write_text("other")
        with self.assertRaises(ValueError):
            probe.receiver_nodes(self.root)
        with patch("visus_g20s.os.fstat") as info, patch("visus_g20s.fcntl.ioctl") as ioctl:
            info.return_value.st_mode = 0o020600
            info.return_value.st_rdev = probe.os.makedev(13, 69)
            with patch.object(Path, "resolve", return_value=node.parent), self.assertRaises(ValueError):
                probe.prepare(7, node)
            ioctl.assert_not_called()

    def test_filter_contains_only_candidate_codes(self):
        def inspect(fd, request, packed):
            kind, length, address = struct.unpack("@IIQ", packed)
            self.assertEqual((fd, request, kind), (7, 0x40104593, 1))
            mask = int.from_bytes(ctypes.string_at(address, length), "little")
            self.assertEqual(mask, sum(1 << n for n in (28, 96, 272, 352, 353)))

        with patch("visus_g20s.fcntl.ioctl", side_effect=inspect):
            probe.mask(7, probe.EV_KEY, probe.BUTTONS)

    def test_tap_hold_repeat_unrelated_keys_and_overflow(self):
        held, results = {}, []
        def send(sec, micros, code, value, kind=1):
            probe.observe(probe.EVENT.pack(sec, micros, kind, code, value), "unit", held, results, 0, 15_000_000)
        send(0, 0, 30, 1)
        send(0, 0, 88, 1)
        send(0, 0, 272, 2)
        send(1, 0, 272, 1)
        send(1, 80000, 272, 0)
        send(2, 0, 272, 1)
        send(3, 0, 272, 2)
        send(4, 0, 272, 0)
        self.assertEqual(held, {})
        self.assertEqual(results, [("unit", "BTN_LEFT", 80, 0), ("unit", "BTN_LEFT", 2000, 1)])
        with self.assertRaises(ValueError):
            send(5, 0, 3, 0, kind=0)

    def test_collection_window_and_cleanup(self):
        node = self.device("event2")
        def key(second, code, value):
            return probe.EVENT.pack(second, 0, 1, code, value)
        events = (key(9, 28, 1) + key(10, 28, 0) + key(11, 30, 1) +
                  key(12, 352, 1) + key(13, 352, 2) + key(14, 352, 0) +
                  key(25, 272, 1) + key(26, 272, 0))
        output = io.StringIO()
        with (patch.object(probe, "receiver_nodes", return_value=[(node, 2)]),
              patch.object(probe, "prepare") as prepare,
              patch.object(probe.os, "open", return_value=7) as opened,
              patch.object(probe.os, "read", return_value=events),
              patch.object(probe.os, "close") as closed,
              patch.object(probe.select, "select", return_value=([7], [], [])),
              patch.object(probe.time, "monotonic_ns", side_effect=[10**10, 10**10, 25 * 10**9]),
              redirect_stdout(output)):
            probe.main()
        opened.assert_called_once_with("/dev/input/event2", probe.os.O_RDONLY | probe.os.O_NONBLOCK | probe.os.O_NOFOLLOW)
        prepare.assert_called_once_with(7, node)
        closed.assert_called_once_with(7)
        self.assertEqual(output.getvalue().splitlines()[1:], ["USB interface 02 / event2  KEY_OK  2000 ms  repeats 1"])

    def test_incomplete_press_and_out_of_order_release(self):
        held, results = {}, []
        probe.observe(probe.EVENT.pack(2, 0, 1, 352, 1), "unit", held, results, 0, 3_000_000)
        probe.observe(probe.EVENT.pack(3, 0, 1, 352, 0), "unit", held, results, 0, 3_000_000)
        self.assertTrue(held)
        self.assertFalse(results)
        with self.assertRaises(ValueError):
            probe.observe(probe.EVENT.pack(1, 0, 1, 352, 0), "unit", held, results, 0, 3_000_000)


class ApprovalTest(unittest.TestCase):
    def test_request_purpose_matrix(self):
        # Exercise the actual CLI with a connected socketpair only. Capture
        # the requested destination instead of connecting to a service.
        import runpy
        import socket
        from unittest.mock import MagicMock, Mock

        purposes = ("spotify", "phone", "share", "revoke", "jellyfin", "ha-save")
        for purpose in purposes:
            arg = "--request" if purpose == "spotify" else "--request-" + purpose
            replies = (*purposes, "", "missing-ready", "truncated")
            for reply in replies + (("duplicate",) if purpose == "ha-save" else ()):
                reader, writer = socket.socketpair()
                with self.subTest(purpose=purpose, reply=reply), reader, writer, tempfile.TemporaryFile() as prompt:
                    prompt.write(b"A")
                    prompt.seek(0)
                    wire = "ready\n" + (reply + "\n" if reply else "")
                    if reply == "missing-ready":
                        wire = purpose + "\n"
                    elif reply == "truncated":
                        wire = "ready\n" + purpose
                    elif reply == "duplicate":
                        wire = "ready\nha-save\nha-save\n"
                    channel = MagicMock()
                    channel.__enter__.return_value = channel
                    channel.makefile.side_effect = reader.makefile
                    channel.fileno.side_effect = reader.fileno
                    clock = [100_000_000_000]
                    if purpose == "ha-save" and reply != "missing-ready":
                        writer.sendall(b"ready\n")
                        def answer(_):
                            clock[0] += 2_200_000_000
                            writer.sendall(wire.removeprefix("ready\n").encode())
                            writer.shutdown(socket.SHUT_WR)
                        channel.sendall.side_effect = answer
                    else:
                        writer.sendall(wire.encode())
                        writer.shutdown(socket.SHUT_WR)
                    with patch("socket.socket", return_value=channel), \
                            patch("time.monotonic_ns", side_effect=lambda: clock[0]), \
                            patch("time.clock_gettime_ns", side_effect=lambda _: clock[0] + 90_000_000_000), \
                            patch.object(sys, "argv", ["fixture", arg]), \
                            patch.object(sys, "stdin", prompt), \
                            patch("os.uname", return_value=Mock(machine="x86_64")), \
                            redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as result:
                        runpy.run_path(probe.__file__, run_name="__main__")
                    channel.connect.assert_called_once_with(f"/run/visus-{purpose}-approval.sock")
                    if purpose == "ha-save" and reply != "missing-ready":
                        channel.sendall.assert_called_once_with(b"A")
                    else:
                        channel.sendall.assert_not_called()
                    self.assertEqual(output.getvalue(), "" if reply == "missing-ready" else "ready\n")
                    self.assertEqual(result.exception.code, 0 if reply == purpose else 1)

    def test_premature_save_result(self):
        # A late process exit cannot turn bytes sent before the prompt
        # (or the first byte just after arming) into a physical hold.
        import socket
        from unittest.mock import MagicMock

        for scenario in ("coalesced", "split", "early"):
            reader, writer = socket.socketpair()
            with self.subTest(scenario=scenario), reader, writer:
                channel = MagicMock()
                channel.__enter__.return_value = channel
                channel.makefile.side_effect = reader.makefile
                channel.fileno.side_effect = reader.fileno
                writer.sendall(b"ready\nha-save\n" if scenario == "coalesced" else b"ready\n")
                def prompt(_):
                    if scenario == "split":
                        writer.sendall(b"h")
                    return True
                def answer(_):
                    writer.sendall({"coalesced": b"", "split": b"a-save\n", "early": b"ha-save\n"}[scenario])
                    writer.shutdown(socket.SHUT_WR)
                channel.sendall.side_effect = answer
                with patch("socket.socket", return_value=channel), \
                        patch.object(probe, "save_prompt_ready", side_effect=prompt), \
                        redirect_stdout(io.StringIO()):
                    self.assertFalse(probe.request("ha-save"))
                if scenario != "early":
                    channel.sendall.assert_not_called()

    def simulate(self, events, disconnected=False, release_sync=None, *, ack=None,
                 ack_ms=0, suspend_ms=0):
        # Reconstruct the measured tap and hold. Times are relative to
        # readiness, in milliseconds. Use a private socket and fake evdev.
        import socket
        from contextlib import ExitStack
        clock = [100_000_000_000]
        boot_samples = iter((0, ack_ms))
        def boot():
            # Different epoch. Advance only BOOTTIME during a simulated
            # sleep between press and release, never retime evdev.
            if current is None:
                return 800_000_000_000 + next(boot_samples) * 1_000_000
            return clock[0] + 700_000_000_000 + (suspend_ms if current[2] == 0 else 0) * 1_000_000
        packets = iter(events)
        def select_next(inputs, *_):
            nonlocal current
            current = next(packets, None)
            if current is None:
                return [], [], []
            clock[0] = 100_000_000_000 + current[0] * 1_000_000
            return inputs if disconnected else [inputs[1]], [], []
        current = None
        def read(*_):
            ms, code, value, *extra = current
            sec, usec = divmod(100_000_000 + (ms - (extra[0] if extra else 0)) * 1000, 1000000)
            data = probe.EVENT.pack(sec, usec, 0 if code == 3 else 1, code, value)
            if value == 0 and release_sync is not None:
                data += probe.EVENT.pack(sec, usec, 0, release_sync, 0)
            return data
        with ExitStack() as stack:
            sender, receiver = socket.socketpair()
            stack.enter_context(sender)
            stack.enter_context(receiver)
            if ack is not None:
                receiver.sendall(ack)
                if not ack:
                    receiver.shutdown(socket.SHUT_WR)
            stack.enter_context(patch.object(probe, "boot_ns", side_effect=boot))
            stack.enter_context(patch.object(probe.time, "monotonic_ns", side_effect=lambda: clock[0]))
            stack.enter_context(patch.object(probe.select, "select", side_effect=select_next))
            stack.enter_context(patch.object(probe.os, "read", side_effect=read))
            result = probe.monitor(7, sender, save=ack is not None)
            self.assertEqual(receiver.recv(32), b"ready\n")
            return result

    def test_release_batch_overflow(self):
        events = [(1000, 353, 1), (3200, 353, 0)]
        self.assertTrue(self.simulate(events, release_sync=0))  # SYN_REPORT
        self.assertFalse(self.simulate(events, release_sync=3))  # SYN_DROPPED

    def test_measured_select_sequence(self):
        events = [(100, 353, 1), (268, 353, 0), (1000, 353, 1)]
        events.extend((1500 + n * 31, 353, 2) for n in range(124))
        self.assertFalse(self.simulate(events))
        self.assertTrue(self.simulate(events + [(5454, 353, 0)]))

    def test_reject_incomplete_stale_and_wrong_input(self):
        press = (1000, 353, 1)
        release = (3200, 353, 0)
        for events in (
            [], [press], [release], [press, (2999, 353, 0)], [press, (7100, 353, 0)],
            [(0, 353, 1, 200), release], [press, (4100, 353, 0, 900)],
            [press, (15000, 353, 0)], [press, (2000, 3, 0), release],
            [press, (2000, 353, 1), release], [(100, 353, 2), release],
            [(100, 28, 1), (2400, 28, 0)], [(100, 272, 1), (2400, 272, 0)],
        ):
            with self.subTest(events=events):
                self.assertFalse(self.simulate(events))
        self.assertFalse(self.simulate([press, release], disconnected=True))

    def test_save_requires_new_press_after_ready(self):
        # A held opener cannot become a fresh approval through autorepeat.
        old = [(0, 353, 1, 100), (1000, 353, 2), (2700, 353, 0)]
        self.assertFalse(self.simulate(old, ack=b"A"))
        for duration in (1999, 2000, 6000, 6001):
            events = old + [(4000, 353, 1), (5000, 353, 2), (4000 + duration, 353, 0)]
            self.assertEqual(self.simulate(events, ack=b"A"), 2000 <= duration <= 6000)

    def test_save_arming_and_suspend(self):
        events = [(1000, 353, 1), (3200, 353, 0)]
        for ack in (b"", b"B", b"AA"):
            self.assertFalse(self.simulate(events, ack=ack))
        self.assertFalse(self.simulate(events, ack=b"A", ack_ms=2000))
        self.assertFalse(self.simulate(events, ack=b"A", disconnected=True))
        self.assertTrue(self.simulate(events, ack=b"A"))
        for gap in (4000, 31000):
            self.assertFalse(self.simulate(events, ack=b"A", suspend_ms=gap))
        self.assertFalse(self.simulate([(1000, 353, 1), (4100, 353, 0, 900)], ack=b"A"))

    def test_dashboard_ready_byte_and_deadline(self):
        for data in (b"", b"B", b"AA", b"A\n", b"A"):
            with tempfile.TemporaryFile() as prompt, patch.object(sys, "stdin", prompt):
                prompt.write(data)
                prompt.seek(0)
                self.assertEqual(probe.save_prompt_ready(probe.boot_ns()), data == b"A")
        with tempfile.TemporaryFile() as prompt, patch.object(sys, "stdin", prompt):
            prompt.write(b"A")
            prompt.seek(0)
            with patch.object(probe, "boot_ns", side_effect=[0, 0, 2_000_000_000]):
                self.assertFalse(probe.save_prompt_ready(0))

    def test_device_access_fails_closed(self):
        node = Path("/fixture/event7")
        with (patch.object(probe.os, "fstat") as info, patch.object(probe.grp, "getgrnam") as group,
              patch.object(probe.os, "listxattr", return_value=[]) as attrs,
              patch.object(probe.os, "stat") as current):
            group.return_value.gr_gid = 81
            def metadata(mode=0o20660, uid=0, gid=81, inode=10):
                return probe.os.stat_result((mode, inode, 1, 1, uid, gid, 0, 0, 0, 0))
            current.return_value = info.return_value = metadata()
            probe.check_access(7, node)
            for info.return_value in (metadata(0o20666), metadata(uid=1000), metadata(gid=100), metadata(inode=11)):
                with self.assertRaises(ValueError):
                    probe.check_access(7, node)
            info.return_value = metadata()
            attrs.return_value = ["system.posix_acl_access"]
            with self.assertRaises(ValueError):
                probe.check_access(7, node)

    def test_socket_service_rechecks_receiver_before_reply(self):
        import socket
        node = Path("/fixture/event7")
        for purpose, replacement in (("spotify", node), ("phone", node), ("share", node),
                                     ("revoke", node), ("revoke", Path("/fixture/event8")),
                                     ("jellyfin", node), ("jellyfin", Path("/fixture/event8")),
                                     ("ha-save", node), ("ha-save", Path("/fixture/event8")),
                                     ("share", Path("/fixture/event8"))):
            client, server = socket.socketpair()
            with (client, server, patch.object(probe, "select_node", side_effect=[node, replacement]),
                  patch.object(probe.fcntl, "flock") as lock,
                  patch.object(probe.os, "open", return_value=7) as opened,
                  patch.object(probe.os, "close") as closed, patch.object(probe, "prepare") as prepare,
                  patch.object(probe, "check_access") as check, patch.object(probe, "monitor", return_value=True)):
                probe.serve(server, purpose=purpose)
                lock.assert_called_once_with(7, probe.fcntl.LOCK_EX | probe.fcntl.LOCK_NB)
                server.shutdown(socket.SHUT_WR)
                opened.assert_called_once_with("/dev/input/event7", probe.os.O_RDONLY | probe.os.O_NONBLOCK | probe.os.O_NOFOLLOW)
                prepare.assert_called_once_with(7, node, [353])
                self.assertEqual(check.call_count, 2)
                expected = (purpose + "\n").encode()
                self.assertEqual(client.recv(16), expected if node == replacement else b"")
                closed.assert_called_once_with(7)

    def test_an_existing_receiver_check_prevents_a_second_prompt(self):
        import socket
        with tempfile.TemporaryDirectory() as root:
            node = Path(root) / "event7"
            node.touch()
            with node.open("rb") as first, node.open("rb") as second:
                probe.fcntl.flock(first, probe.fcntl.LOCK_EX | probe.fcntl.LOCK_NB)
                client, server = socket.socketpair()
                with (client, server, patch.object(probe, "select_node", return_value=node),
                      patch.object(probe.os, "open", side_effect=lambda *_: probe.os.dup(second.fileno())),
                      patch.object(probe, "monitor") as monitor):
                    for purpose in ("phone", "ha-save"):
                        with self.assertRaises(BlockingIOError):
                            probe.serve(server, purpose=purpose)
                    monitor.assert_not_called()
                    server.shutdown(socket.SHUT_WR)
                    self.assertEqual(client.recv(16), b"")
