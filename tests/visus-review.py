"""Private Actuarius review, fake turns and a disposable TLS receiver (Xvfb only)."""
import asyncio
from contextlib import asynccontextmanager
import json
import os
import ssl
import time
import unittest
from unittest.mock import patch

import test_visus_core as tv
import review


class Trial(tv.CoreTest):
    async def test_private_display(self):
        # Refuse before even asking for a turn if the later review
        # cannot fit. No provider, real prompt or credentials involved.
        for width, height in ((480, 320), (663, 800), (1280, 515)):
            with patch.object(review.tk.Tk, "winfo_screenwidth", return_value=width), \
                    patch.object(review.tk.Tk, "winfo_screenheight", return_value=height):
                async with asyncio.timeout(2):
                    self.assertIsNone(await review.authorize("Unwind"))
                    self.assertFalse(await review.review(None))

        labels = tuple(f"ABCD-1234-{i:04X}" for i in range(32))
        preview = tv.actuarius.Preview("https://tv.invalid", labels, (("W" * 120, "M" * 200),) * 4)
        with review.private_window() as window:
            dialog = review.Review(window, preview)
            window.update()
            for control in (dialog.cancel, dialog.send, dialog.check):
                self.assertTrue(control.winfo_viewable())
                self.assertGreaterEqual(control.winfo_width(), control.winfo_reqwidth())
            text = dialog.body.get("1.0", "end")
            self.assertIn("Anyone near the TV", text)
            self.assertIn("   ·   ".join(labels), text)
            self.assertFalse(dialog.ready())
            dialog.body.yview_moveto(1)
            window.update()
            dialog.ready()
            dialog.check.invoke()
            self.assertTrue(dialog.ready())
            dialog.body.yview_moveto(0)
            window.update()
            dialog.send.invoke()
            self.assertIsNone(dialog.decision)
            self.assertFalse(dialog.consent.get())

    async def open_review(self, task):
        for _ in range(100):
            await asyncio.sleep(.02)
            if task.done():
                self.fail(f"Review exited early: {task.result()}")
            if self.window and self.window.body.winfo_viewable():
                return self.window
        self.fail("Review did not appear")

    async def test_review(self):
        real = review.Review

        def observe(*args, **kwargs):
            self.window = real(*args, **kwargs)
            return self.window

        cards = [{"title": "Snow Moon <img> Ω", "reason": "A gentle comedy. $HOME [exit]"},
                 *[{"title": str(i) * 120, "reason": "Z" * 200} for i in range(3)]]

        async def turn(body):
            reply = json.dumps({"cards": cards})
            return "settled", dict(body, state="succeeded", reply=reply,
                                   replies=[dict(bot_id="a", name="Actuarius", text=reply)])

        @asynccontextmanager
        async def invitation():
            grant = await self.core.handle("assistant.invite", {}, True)
            try:
                yield grant
            finally:
                await self.core.handle("assistant.cancel", {}, True)

        self.enterContext(patch.object(review, "Review", observe))
        async with await self.tls_client():
            self.pair.issue()
            self.pair.redeem(self.pair.code)
            device, = (await self.pair.local("status"))["devices"]
            tls = ssl.create_default_context(cafile=str(self.root / "cert"))
            for action in ("decline", "escape", "timeout", "cancel", "audience", "accept"):
                self.window = None
                task = asyncio.create_task(tv.actuarius.recommend(
                    "Unwind", "gentle comedy", turn=turn, origin=self.pair.origin,
                    tls=tls, invitation=invitation, review=review.review))
                dialog = await self.open_review(task)
                self.assertFalse(await review.review(None))  # No overlapping approval.
                text = dialog.body.get("1.0", "end")
                self.assertIn(self.pair.origin, text)
                self.assertIn(device["id"] if action != "accept" else "None", text)
                for card in cards:
                    self.assertIn(card["title"], text)
                    self.assertIn(card["reason"], text)
                self.assertEqual(dialog.check["state"], "disabled")
                dialog.send.invoke()
                self.assertIsNone(dialog.decision)
                dialog.body.yview_moveto(1)
                await asyncio.sleep(.12)
                self.assertEqual(dialog.send["state"], "disabled")
                dialog.check.invoke()
                self.assertEqual(dialog.send["state"], "normal")
                self.assertIsNone(self.core.overlays.current)
                if action == "escape":
                    dialog.window.focus_force()
                    dialog.window.event_generate("<Escape>")
                elif action == "cancel":
                    task.cancel()
                elif action == "decline":
                    dialog.cancel.invoke()
                elif action == "timeout":
                    dialog.deadline = time.monotonic() - 1
                    dialog.send.invoke()
                else:
                    if action == "audience":
                        self.pair.revoke_one({"id": device["id"]})
                    dialog.send.invoke()
                if action == "cancel":
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                else:
                    result = await asyncio.wait_for(task, 2)
                    expected = {"accept": "accepted", "audience": "refused"}.get(action, "declined")
                    self.assertEqual(result, expected)
                self.assertFalse(self.core.assistant.key)
                if action != "accept":
                    self.assertIsNone(self.core.overlays.current)
            shown = self.core.overlays.current["components"]
            self.assertEqual([(i["text"], i["reason"]) for i in shown],
                             [(i["title"], i["reason"]) for i in cards])


if __name__ == "__main__":
    if not os.getenv("VISUS_TEST_REVIEW"):
        raise SystemExit("Use a disposable display; see OVERLAYS.md")
    unittest.main(defaultTest=["Trial.test_private_display", "Trial.test_review"])
