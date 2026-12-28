import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from visus import display
from visus.core import systeminfo as system


class SystemSettingsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.mock(system, "CONFIG", self.root)
        self.mock(display, "PROFILE", self.root / "output.json")
        self.mock(system, "_pending", None)
        self.timer = self.mock(system.threading, "Timer")
        self.monitor = {"name": "HDMI-A-1", "width": 1920, "height": 1080,
                        "availableModes": ["1920x1080@60.00Hz", "1920x1080@59.94Hz", "bad"],
                        "scale": 1, "refreshRate": 59.94003}
        self.run = self.mock(system, "_run", side_effect=self.command)
        self.selection = {"output": "HDMI-A-1", "mode": "1920x1080@60.00Hz", "scale": 1.5}

    def mock(self, module, key, *args, **kwargs):
        p = patch.object(module, key, *args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def command(self, *args):
        if args == ("hyprctl", "-j", "monitors"):
            return json.dumps([self.monitor])
        if args[:2] == ("visus-display", "test"):
            self.monitor.update(scale=float(args[-1]), refreshRate=float(args[-2].split("@")[1][:-2]))
        elif args == ("visus-display", "default"):
            self.monitor.update(scale=1, refreshRate=60)
        else:
            self.fail(f"Unexpected command {args}")

    def test_requires_confirmation_and_restores_at_startup(self):
        self.assertEqual(system.handle("display", {})["mode"], "1920x1080@59.94Hz")
        result = system.handle("setDisplay", self.selection)
        self.assertFalse(display.PROFILE.exists())
        with self.assertRaises(ValueError):
            system.handle("confirmDisplay", {"preview": "expired"})
        system.handle("confirmDisplay", {"preview": result["preview"]})
        self.timer.return_value.cancel.assert_called_once()
        with patch.object(display, "apply", return_value=True) as apply:
            self.assertTrue(display.restore(self.monitor))
            apply.assert_called_once_with("HDMI-A-1", "1920x1080", "60.00", 1.5)
        result = system.handle("setDisplay", {"mode": "auto"})
        self.assertTrue(system.handle("confirmDisplay", {"preview": result["preview"]})["automatic"])
        self.assertEqual(json.loads(display.PROFILE.read_text()), {})

    def test_expired_preview_cannot_win_a_delayed_timer(self):
        # The timer and an OK press both need the display lock. Check the
        # deadline even if the request acquires it before the timer.
        with patch.object(system.time, "monotonic", return_value=100) as clock:
            for delay in (0, system.PREVIEW_SECONDS):
                clock.return_value = 100
                result = system.handle("setDisplay", self.selection)
                clock.return_value += delay
                real_display = system.display

                def slow_display():
                    state = real_display()
                    clock.return_value = 100 + system.PREVIEW_SECONDS
                    return state

                with patch.object(system, "display", side_effect=slow_display):
                    with self.assertRaisesRegex(ValueError, "expired"):
                        system.handle("confirmDisplay", {"preview": result["preview"]})
                self.assertIsNone(system._pending)
                self.assertEqual(self.monitor["scale"], 1)
                self.assertFalse(display.PROFILE.exists())

    def test_preview_expiry_reverts_and_cannot_revert_another_preview(self):
        result = system.handle("setDisplay", self.selection)
        self.assertEqual(self.monitor["scale"], 1.5)
        callback = self.timer.call_args.args[1]
        callback(*self.timer.call_args.kwargs["args"])
        self.assertEqual(self.monitor["scale"], 1)
        self.assertEqual(self.monitor["refreshRate"], 59.94)
        second = system.handle("setDisplay", self.selection)
        callback(result["preview"])
        self.assertEqual(self.monitor["scale"], 1.5)
        system.handle("cancelDisplay", {"preview": second["preview"]})
        self.assertEqual(self.monitor["scale"], 1)
        self.assertFalse(display.PROFILE.exists())

    def test_rejected_scale_rolls_back(self):
        def fail(*args):
            if args[-1] == "1.5":
                raise subprocess.CalledProcessError(1, args)
            return self.command(*args)
        self.run.side_effect = fail
        with self.assertRaises(subprocess.CalledProcessError):
            system.handle("setDisplay", self.selection)
        self.run.assert_called_with("visus-display", "test", "HDMI-A-1", "1920x1080@59.94Hz", "1")
        self.assertFalse(display.PROFILE.exists())

    def test_missing_saved_mode_falls_back_to_auto(self):
        display.PROFILE.write_text(json.dumps({**self.selection, "mode": "3840x2160@60.00Hz"}))
        with patch.object(display, "apply", return_value=True) as apply:
            self.assertTrue(display.restore(self.monitor))
            apply.assert_called_once_with("HDMI-A-1", "1920x1080", "60.00")

    def test_invalid_changes_never_reach_display(self):
        for change in ({"scale": True}, {"scale": 99}, {"mode": "bad"},
                       {"output": "other"}, {"mode": "3840x2160@60Hz"}, {"extra": 1}):
            with self.assertRaises(ValueError):
                system.handle("setDisplay", {**self.selection, **change})
        self.assertTrue(all(call.args[0] == "hyprctl" for call in self.run.call_args_list))
        with patch.object(display.subprocess, "run") as run:
            self.assertFalse(display.apply('a"', "1920x1080", "60"))
            self.assertFalse(display.apply("HDMI-A-1", "1920x1080", "60", "2"))
            run.assert_not_called()

    def test_appearance_preferences(self):
        self.assertEqual(system.handle("preferences", {}), {"textSize": 90, "timeout": 0, "saver": 3,
                         "saverMusic": True, "wallpaper": "aurora", "animations": True, "homeLayout": "classic"})
        system.handle("setDisplay", {"homeLayout": "dock"})
        with self.assertRaises(ValueError):
            system.handle("setDisplay", {"homeLayout": "unknown"})
        system.handle("setDisplay", {"timeout": 10, "animations": False, "saver": 1, "saverMusic": False})
        with self.assertRaises(ValueError):
            system.handle("setDisplay", {"saverMusic": 1})
        with self.assertRaises(ValueError):
            system.handle("setDisplay", {"saver": True})
        system.handle("setDisplay", {"wallpaper": "solid", "textSize": 80})
        for change in ({"textSize": 45}, {"timeout": False}, {"wallpaper": "file:///x"}, {"animations": 1}):
            with self.assertRaises(ValueError):
                system.handle("setDisplay", change)
        self.assertEqual(system.preferences(), {"textSize": 80, "timeout": 10, "saver": 1,
                         "saverMusic": False, "wallpaper": "solid", "animations": False, "homeLayout": "dock"})

    def test_post_save_monitor_failure(self):
        queued, events = [], []
        failure = RuntimeError("Monitor unavailable")
        self.run.side_effect = failure

        def change():
            with self.assertRaises(RuntimeError) as caught:
                system.handle("setDisplay", {"homeLayout": "dock"}, recover=lambda *args: queued.append(args))
            self.assertIs(caught.exception, failure)
            self.assertEqual(len(queued), 1)
            return queued.pop()

        snapshot = change()
        # A monitor worker can still own LOCK when the loop gets the callback.
        with system.LOCK:
            system.publish_recovery(*snapshot, events.append)
        expected = system.preferences()
        self.assertEqual(expected["homeLayout"], "dock")
        self.assertEqual(events, [expected])

        for restore in (False, True):
            stale = change()
            self.run.side_effect = self.command
            system.handle("setDisplay", {"homeLayout": "classic"})
            if restore:
                system.handle("setDisplay", {"homeLayout": "dock"})
            system.publish_recovery(*stale, events.append)
            self.assertEqual(events, [expected])
            self.run.side_effect = failure

    def test_only_complete_saved_appearance_can_recover(self):
        path = self.root / "appearance.json"
        failure = RuntimeError("Monitor unavailable")
        queued = []

        def broken_monitor(*args):
            if replacement is None:
                path.unlink()
            else:
                path.write_text(json.dumps(replacement))
            raise failure

        self.run.side_effect = broken_monitor
        defaults = system.preferences()
        for replacement in (None, {}, {"homeLayout": "dock"}, dict(defaults, saverMusic=1),
                            dict(defaults, homeLayout="unknown"), dict(defaults, timeout=False)):
            with self.assertRaises(RuntimeError) as caught:
                system.handle("setDisplay", {"homeLayout": "dock"}, recover=lambda *args: queued.append(args))
            self.assertIs(caught.exception, failure)
        self.assertEqual(queued, [])

        replacement = dict(defaults, textSize=80)
        with self.assertRaises(RuntimeError) as caught:
            system.handle("setDisplay", {"homeLayout": "dock"}, recover=lambda *args: queued.append(args))
        self.assertIs(caught.exception, failure)
        self.assertEqual(queued.pop()[1], replacement)  # Reread, not the submitted patch.
        with self.assertRaises(RuntimeError) as caught:
            system.handle("setDisplay", {"homeLayout": "dock"}, recover=lambda *_: 1 / 0)
        self.assertIs(caught.exception, failure)

    def test_no_reconciliation_for_failed_write_or_mode_preview(self):
        queued = []

        def recover(*args):
            queued.append(args)

        with patch.object(system, "_save", side_effect=OSError):
            with self.assertRaises(OSError):
                system.handle("setDisplay", {"homeLayout": "dock"}, recover=recover)
        result = system.handle("setDisplay", self.selection, recover=recover)
        with self.assertRaises(ValueError):
            system.handle("setDisplay", {"homeLayout": "dock"}, recover=recover)
        system.handle("cancelDisplay", {"preview": result["preview"]})
        self.run.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            system.handle("setDisplay", self.selection, recover=recover)
        self.assertEqual(queued, [])

    def test_network_with_ipv6(self):
        self.run.side_effect = ["connected", "GENERAL.DEVICE:enp2\nGENERAL.TYPE:ethernet\n"
                               "GENERAL.STATE:100 (connected)\nIP4.ADDRESS[1]:192.0.2.2/24\n"
                               "IP6.ADDRESS[1]:2001:db8::1/64\n\nGENERAL.DEVICE:lo\nGENERAL.TYPE:loopback"]
        result = system.handle("network", {})
        self.assertEqual(result["devices"], [{"name": "enp2", "type": "ethernet", "state": "connected",
                                                "addresses": ["192.0.2.2", "2001:db8::1"]}])

    def test_metrics_and_optional_temperature(self):
        self.mock(system, "PROC", self.root)
        self.mock(system, "SYS", self.root)
        self.mock(system, "_cpu", side_effect=[(100, 25), (200, 105)])
        self.mock(system.time, "sleep")
        (self.root / "meminfo").write_text("MemTotal: 1024 kB\nMemAvailable: 256 kB")
        (self.root / "cpuinfo").write_text("model name: Test CPU")
        (self.root / "uptime").write_text("121.00 30.10")
        result = system.handle("status", {})
        self.assertEqual(result["cpuPercent"], 20)
        self.assertEqual(result["ramUsed"], 768 * 1024)
        self.assertEqual(result["uptime"], 121)
        self.assertIsNone(result["cpuTemperature"])
        sensor = self.root / "class/hwmon/hwmon0"
        sensor.mkdir(parents=True)
        (sensor / "name").write_text("coretemp")
        (sensor / "temp1_input").write_text("47000")
        self.assertEqual(system._temperature(), 47)
