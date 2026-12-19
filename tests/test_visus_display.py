import unittest
from unittest.mock import call, patch

from visus import display


class DisplayTests(unittest.TestCase):
    def test_select_advertised_modes(self):
        modes = ["3840x2160@30.00Hz", "1920x1080@60.00Hz", "1920x1080@50.00Hz"]
        self.assertEqual(display.choose(modes), ("1920x1080", "60.00"))
        modes.append("3840x2160@59.94Hz")
        self.assertEqual(display.choose(modes), ("3840x2160", "59.94"))
        modes.append("3840x2160@60.00Hz")
        self.assertEqual(display.choose(modes), ("3840x2160", "60.00"))
        self.assertEqual(display.choose(modes, full_hd=True), ("1920x1080", "60.00"))

    @patch.object(display, "apply")
    def test_unknown_display_keeps_preferred_mode(self, apply):
        panel = {"name": "HDMI-A-1", "availableModes": ["1280x720@60Hz"]}
        self.assertTrue(display.configure(panel, False))
        self.assertFalse(display.configure(panel, True))
        apply.assert_not_called()

    @patch.object(display, "apply", side_effect=[False, True])
    def test_failed_4k_retries_full_hd(self, apply):
        panel = {
            "name": "HDMI-A-1",
            "availableModes": ["3840x2160@60.00Hz", "1920x1080@59.94Hz"],
        }
        self.assertTrue(display.configure(panel, False))
        self.assertEqual(apply.call_args_list, [
            call("HDMI-A-1", "3840x2160", "60.00"),
            call("HDMI-A-1", "1920x1080", "59.94"),
        ])
