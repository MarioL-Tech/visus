"""Optional offline interoperability test. Run only with a trusted Relay checkout."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import sys
import tempfile
import unittest
from unittest.mock import patch

if "--desktop" in sys.argv:
    from visus_display import require_x11
    require_x11()

import test_visus_core as tv


def isolated():
    parent = os.getenv("VISUS_TEST_PARENT_NET")
    return (parent and parent != os.readlink("/proc/self/ns/net")
            and [name for _, name in socket.if_nameindex()] == ["lo"])


class Trial(tv.CoreTest):
    async def test_round_trip(self):
        # Reuse the trusted synthetic subscription fixture, replacing only
        # its greeting in a temporary copy. Never edit Relay or use live auth.
        import provider
        cards = [{"title": "Snow Moon", "reason": "A gentle mystery."},
                 {"title": "Paper Sun", "reason": "A quiet comedy."}]
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            fixture = provider.ROOT / "tests/openai-fixture.mjs"
            source = fixture.read_text()
            greeting = "['Grüße ', '🌄']"
            self.assertEqual(source.count(greeting), 1)
            reply = json.dumps({"cards": cards})
            replacement = home / "tests/openai-fixture.mjs"
            replacement.parent.mkdir()
            replacement.write_text(source.replace(greeting, json.dumps([reply[:10], reply[10:]])))
            state = home / ".local/state/atrium-relay/chatgpt"
            state.mkdir(parents=True, mode=0o700)
            scenario = state / "scenario"
            token = secrets.token_urlsafe(32)
            with patch.object(provider, "ROOT", home), provider.fixture(home):
                scenario.write_text("login")
                provider.auth("login")
                scenario.write_text("ok")
                with provider.serve(home / "model.sqlite", token, model="chatgpt"):
                    await self.check_receiver(provider, token, state, cards)

    async def check_receiver(self, provider, token, state, cards):
        core = self.core
        async with await self.tls_client():
            tls = ssl.create_default_context(cafile=str(self.root / "cert"))

            async def turn(body):
                events = await asyncio.to_thread(lambda: list(provider.stream(token, provider.MAIN, body)))
                self.assertTrue(any(event == "delta" for event, _ in events))
                return events[-1]

            async def authorize(mood):
                self.assertEqual(mood, "Unwind")
                self.assertFalse((state / "payload").exists())
                if desktop:
                    return await owner_authorize(mood)
                return "gentle comedy"

            async def review(preview):
                self.assertEqual(preview.cards, tuple((c["title"], c["reason"]) for c in cards))
                self.assertIsNone(core.overlays.current)
                if desktop:
                    return await owner_review(preview)
                return True  # Simulated private owner only in this isolated test.

            # Only the TV-side fixture touches Core's local control API.
            # The companion receives a one-shot link, not a Unix socket.
            link = await core.handle("assistant.link", {}, True)
            events = asyncio.Queue()
            core.subscribers[events] = True
            async with asyncio.TaskGroup() as group:
                task = group.create_task(tv.actuarius.listen_once(link=link, authorize=authorize,
                    turn=turn, origin=core.pairing.origin, tls=tls, review=review))
                offer = await asyncio.wait_for(events.get(), 3)
                await core.handle("assistant.ask", {"id": offer["filmOffer"], "mood": 1}, True)
            result = task.result()
            if desktop and result == "declined":
                self.assertIsNone(core.overlays.current)
                self.assertFalse(core.assistant.key)
                print("Declined. No cards sent.")
                return
            self.assertEqual(result, "accepted")
            shown = core.overlays.current
            self.assertEqual([item["text"] for item in shown["components"]], [c["title"] for c in cards])
            self.assertEqual(shown["duration"], 30000)
            self.assertFalse(core.assistant.key or core.media.active or core.pairing.devices)
            prompt = (state / "payload").read_text()
            self.assertIn("Unwind", prompt)
            if not desktop:
                self.assertIn("gentle comedy", prompt)
            self.assertFalse(token in prompt or core.pairing.origin in prompt)
            self.assertNotIn(link["link"], prompt)
            if desktop:
                print("Accepted by the disposable receiver. No real TV contacted.")


if __name__ == "__main__":
    if not isolated():
        raise SystemExit("Requires a fresh loopback-only network namespace")
    desktop = "--desktop" in sys.argv
    if desktop:
        sys.argv.remove("--desktop")
        from review import authorize as owner_authorize, review as owner_review
    relay = Path(sys.argv.pop(1)).resolve()
    os.chdir(relay)
    sys.path.insert(0, str(relay / "tests"))
    unittest.main(defaultTest="Trial.test_round_trip")
