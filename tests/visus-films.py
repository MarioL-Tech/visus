"""Optional offline Relay film fixture with real loopback Visus WSS and HTTPS."""
import asyncio
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import time
import unittest
from unittest.mock import patch

import test_visus_core as tv
import films


class Trial(tv.CoreTest):
    async def test_films(self):
        import film_fixture as relay

        async with await self.tls_client():
            origin = self.pair.origin
            tls = ssl.create_default_context(cafile=str(self.root / "cert"))
            self.pair.issue()
            self.pair.redeem(self.pair.code)
            labels = [d["id"] for d in (await self.pair.local("status"))["devices"]]
            for stop in ("ask-logout", "show-logout", "ask-revoke", "show-revoke",
                         "ask-back", "show-back", None):
                events = asyncio.Queue()
                self.core.subscribers[events] = True
                self.addCleanup(self.core.subscribers.pop, events, None)
                with relay.launcher(origin=origin) as (sock, owner, _), patch.object(
                    self.core, "present_picks", wraps=self.core.present_picks
                ) as present:
                    channel = relay.Channel(sock, relay.TARGET, relay.PAIR, origin)
                    link = await self.core.handle("assistant.link", {}, True)
                    task = asyncio.create_task(films.run_once(
                        channel, link=link, origin=origin, tls=tls, target_id=relay.TARGET,
                        pairing_id=relay.PAIR, now_ms=lambda: time.time_ns() // 1000000))
                    try:
                        async with asyncio.timeout(6):
                            offer = (await events.get())["filmOffer"]
                            await self.core.handle("assistant.ask", {"id": offer, "mood": 1}, True)
                            for step in ("ask", "show"):
                                while (view := json.loads(relay.call(relay.LIST, owner)))["stage"] != step:
                                    if task.done():
                                        self.fail(await task)
                                    await asyncio.sleep(.01)
                                present.assert_not_called()
                                self.assertEqual(view["origin"], origin)
                                if step == "ask":
                                    self.assertEqual(view["question"], "Unwind")
                                    self.assertNotIn("cards", view)
                                else:
                                    self.assertEqual(view["browsers"], labels)
                                if stop == step + "-logout":
                                    relay.call("/logout", owner, "POST", 204)
                                    break
                                if stop == step + "-revoke":
                                    relay.decide(owner, view, "revoke")
                                    break
                                if stop == step + "-back":
                                    await self.core.handle("assistant.withdraw", {"id": offer}, True)
                                    break
                                relay.decide(owner, view, step)
                            result = await task
                            self.assertFalse((await events.get())["filmOffer"])
                            self.assertFalse(self.core.films or self.core.assistant.key)
                            if stop:
                                self.assertEqual(result, "declined" if stop.endswith("-revoke") else "withdrawn", stop)
                                if stop.endswith("-back"):
                                    relay.page(owner, "cancelled")
                                    relay.decide(owner, view, step, 409)
                                present.assert_not_called()
                                self.assertIsNone(self.core.overlays.current)
                            else:
                                self.assertEqual(result, "accepted")
                                present.assert_called_once_with({"cards": view["cards"]})
                                relay.page(owner, "accepted")
                                shown = self.core.overlays.current["components"]
                                self.assertEqual([dict(title=c["text"], reason=c["reason"]) for c in shown],
                                                 view["cards"])
                    finally:
                        channel.close()
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)


if __name__ == "__main__":
    parent = os.getenv("VISUS_TEST_PARENT_NET")
    if (not __debug__ or not parent or parent == os.readlink("/proc/self/ns/net")
            or socket.if_nameindex() != [(1, "lo")] or not os.getuid()):
        sys.exit("Requires a disposable loopback-only network namespace")
    if len(sys.argv) != 2:
        sys.exit("Usage: visus-films.py TRUSTED_RELAY_CHECKOUT")
    sys.path.insert(0, str(Path(sys.argv.pop()).resolve() / "tests"))
    unittest.main(argv=[sys.argv[0], "Trial.test_films"])
