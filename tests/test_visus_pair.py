"""One-shot Bluetooth agent checks with memory streams only; no bus or device."""
import asyncio
import runpy
import unittest
from unittest.mock import patch

from visus_wayland import DASHBOARD

try:
    from dbus_next import DBusError
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Requires dbus-next") from exc

PairingAgent = runpy.run_path(str(DASHBOARD.parent / "pair.py"))["PairingAgent"]


class PairTest(unittest.IsolatedAsyncioTestCase):
    async def test_interruption(self):
        for method in ("Cancel", "Release"):
            for queued in (False, True):
                with self.subTest(method=method, queued=queued), patch("builtins.print"):
                    stream = asyncio.StreamReader()
                    agent = PairingAgent("/fixture", stream)
                    prompt = asyncio.create_task(agent.confirm("/fixture", "Compare"))
                    await asyncio.sleep(0)
                    self.assertFalse(prompt.done())
                    if queued:
                        stream.feed_data(b"yes\n")
                        await asyncio.sleep(0)  # Completed read, not yet accepted.
                    getattr(agent, method)()
                    with self.assertRaises(DBusError):
                        await asyncio.wait_for(prompt, 1)
                    stream.feed_data(b"yes\n")
                    with self.assertRaises(DBusError):
                        await agent.confirm("/fixture", "Retry")

    async def test_review(self):
        stream = asyncio.StreamReader()
        agent = PairingAgent("/fixture", stream)
        with patch("builtins.print") as output:
            with self.assertRaises(DBusError):
                await agent.confirm("/other", "Wrong device")
            output.assert_not_called()
            prompt = asyncio.create_task(agent.confirm("/fixture", "Compare"))
            await asyncio.sleep(0)
            with self.assertRaises(DBusError):
                await agent.confirm("/fixture", "Overlapping")
            output.assert_called_once_with("confirm:Compare", flush=True)
            stream.feed_data(b"yes\n")
            await asyncio.wait_for(prompt, 1)
            stream.feed_eof()
            with self.assertRaises(DBusError):
                await agent.confirm("/fixture", "Closed input")
