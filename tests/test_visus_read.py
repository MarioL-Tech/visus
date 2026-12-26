"""VR1. Synthetic local evidence only; inject a reviewed fixture for the joint boundary."""
import asyncio
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / ("machines/visus" if (ROOT / "machines/visus").is_dir() else "visus")
sys.path.insert(0, str(PRODUCT / "core"))
import overlays
from visus_read import Discard, ReadOnce, Screen

CARDS = (("Snow Moon", "A quiet comedy."), ("Café Orbit", "A space mystery."))
STAGES = ("pending", "prepared", "writing", "draining")


class Trial:
    def __init__(self, review, *, index=None, selected=0, deadline=20000, changed=None,
                 output=True, private=False, headphones=False):
        self.now = 0
        attempt, audience, destination = object(), object(), object()
        self.owner = review(attempt, audience, destination, CARDS, deadline)
        # Fixture input only: index models the separate private speech decision,
        # not approval inherited from Show. No speech data enters the overlay.
        if self.owner is not None:
            if index is None:
                self.owner.show()
            else:
                self.owner.show(index=index)
        cards = changed if changed is not None else CARDS
        row = overlays.assistant_row({"cards": [dict(title=t, reason=r) for t, r in cards]})
        self.layers = overlays.Overlays()
        self.visual = self.display("show", row)
        accepted = tuple((item["text"], item["reason"]) for item in self.visual["components"])
        self.screen = Screen(attempt, audience, destination, accepted, selected, self.visual["remainingMs"])
        self.sink = Discard()
        self.read = ReadOnce(self.screen, self.owner, lambda: self.now, self.sink, reviewed_cards=CARDS,
                             verified_output=destination if output else None, private=private, headphones=headphones)

    def display(self, action="status", data=None):
        clock = Mock(monotonic=lambda: self.now / 1000, clock_gettime_ns=lambda kind: self.now * 1_000_000)
        with patch.object(overlays, "time", clock):
            return self.layers.handle(action, data or {})["overlay"]

    def unchanged(self):
        actual = self.display()
        assert actual == dict(self.visual, remainingMs=self.screen.expires_ms - self.now)

    def details(self):
        # The existing visual selection event, then an injected visibility
        # fact. This doesn't render QML or establish physical key provenance.
        item = self.visual["components"][self.screen.selected]
        self.display("event", {"id": self.visual["id"], "revision": 1, "component": item["id"]})
        self.read.details(self.screen, self.screen.selected)
        assert not self.sink.requests and self.read.ticket is None

    def press(self, source="local"):
        self.read.local(source, "down")
        self.read.local(source, "ok")

    def advance(self):
        token = self.read.ticket
        self.read.step(token)
        self.read.step(token)  # Delayed duplicate callback for the same step.

    def start(self, stage):
        self.details()
        self.press()
        for _ in range(STAGES.index(stage)):
            self.advance()
        assert self.read.phase == stage
        assert self.sink.requests == ([] if stage == "pending" else [CARDS[0]])
        assert self.sink.writes == [self.screen.destination] * max(0, STAGES.index(stage) - 1)
        assert not self.sink.completed

    def interrupt(self, loss):
        old = self.screen
        read = self.read
        if loss == "stop":
            read.local("local", "stop")
        elif loss == "revoke":
            self.owner.revoke()
        elif loss == "expiry":
            self.now = 20000
        elif loss == "backwards":
            self.now -= 1
        elif loss == "output":
            read.update(old, None)
        elif loss == "alternate":
            read.update(old, object())
        elif loss in ("attempt", "audience", "destination"):
            read.update(replace(old, **{loss: object()}), old.destination)
        elif loss == "selection":
            read.update(replace(old, selected=1), old.destination)
        elif loss == "replacement":
            read.update(replace(old), old.destination)  # Same titles and index, new presentation.
        elif loss == "focus":
            read.update(None, old.destination)
        elif loss == "details":
            read.details(None, None)
            read.details(old, old.selected)
        else:
            raise AssertionError(loss)
        read.update(old, old.destination)  # Even a complete return cannot rearm.


async def exercise(review):
    # This same consumer exercise can run with an injected, reviewed owner.
    off = Trial(review)
    off.details()
    off.press()
    assert off.read.phase == "visual" and not off.sink.requests and off.read.ticket is None
    off.unchanged()

    positive = Trial(review, index=0)  # Picks starts on card zero.
    r = positive.read
    positive.press()  # No Read action on the poster grid.
    assert r.phase == "ready" and r.ticket is None
    positive.details()  # Ordinary OK, still no speech action.
    positive.press("phone")
    positive.press("speech")
    r.local("local", "down")
    r.local("local", "ok", repeat=True)
    assert r.ticket is None and not positive.sink.requests
    r.local("local", "ok")
    positive.press()
    for expected in ("prepared", "writing", "draining", "complete"):
        positive.now += 1
        positive.advance()
        assert r.phase == expected and positive.sink.completed == (expected == "complete")
    positive.press()
    assert positive.sink.requests == [CARDS[0]]
    assert positive.sink.writes == [positive.screen.destination] * 2 and r.ticket is None
    positive.unchanged()

    # Supplied second-card selection, not a navigation path. A change from
    # zero to one after binding would retire the original in this exercise.
    second = Trial(review, index=1, selected=1)
    second.details()
    second.press()
    for _ in range(4):
        second.advance()
    assert second.sink.requests == [CARDS[1]] and second.sink.completed
    second.unchanged()

    for kwargs in (dict(index=1), dict(index=0, output=False), dict(index=0, private=True),
                   dict(index=0, changed=(CARDS[0], ("Other", "Same first card.")))):
        denied = Trial(review, **kwargs)
        denied.details()
        denied.press()
        denied.advance()
        assert denied.read.ticket is None and not denied.sink.requests
        denied.unchanged()

    for loss in ("stop", "revoke", "selection", "output", "focus", "details"):
        trial = Trial(review, index=0)
        trial.details()
        trial.read.local("local", "down")
        trial.interrupt(loss)
        trial.read.local("local", "ok")
        trial.press()
        assert trial.read.phase == "retired" and trial.read.ticket is None and not trial.sink.requests
        trial.unchanged()

    cases = 0
    for stage in STAGES:
        for loss in ("stop", "revoke", "expiry", "backwards", "focus", "selection", "output",
                     "alternate", "attempt", "audience", "destination", "replacement", "details"):
            trial = Trial(review, index=0)
            trial.now = 5
            trial.start(stage)
            old = trial.read.ticket
            before = list(trial.sink.requests), list(trial.sink.writes)
            trial.interrupt(loss)
            trial.read.step(old)
            trial.press()
            trial.read.step(old)
            assert trial.read.phase == "retired" and trial.read.ticket is None, (stage, loss)
            assert before == (trial.sink.requests, trial.sink.writes)
            assert not trial.sink.completed and trial.sink.flushed == bool(before[0])
            trial.unchanged()
            cases += 1

    # Revocation must also wake an otherwise idle drain without a further tap.
    trial = Trial(review, index=0)
    trial.start("draining")
    watcher = asyncio.create_task(trial.read.watch())
    await asyncio.sleep(0)
    trial.owner.revoke()
    await asyncio.wait_for(watcher, 1)
    assert trial.read.phase == "retired" and trial.sink.flushed and not trial.sink.completed
    trial.unchanged()
    unknown = Trial(review, index=0)
    unknown.start("writing")
    pending = unknown.read.ticket
    unknown.read.result_lost(pending)
    unknown.press()
    unknown.read.step(pending)
    assert unknown.sink.unknown and not unknown.sink.completed
    assert len(unknown.sink.writes) == 1 and unknown.read.ticket is None
    unknown.unchanged()
    return cases


class Stub:
    """Local positive/denial inputs, not evidence about the Relay owner."""
    def __init__(self, attempt, audience, destination, cards, deadline):
        self.handles = attempt, audience, destination
        self.cards, self.deadline = cards, deadline
        self.closed = asyncio.Event()
        self.value = None
        self.used = False

    def show(self, index=None):
        if index is not None:
            self.value = (*self.handles, index, *self.cards[index], self.deadline)

    def decision(self):
        return self.value

    def current(self, value, now):
        return value is self.value and not self.closed.is_set() and now < self.deadline

    def claim(self, value, now):
        if self.used or not self.current(value, now):
            return False
        self.used = True
        return True

    def revoke(self):
        self.closed.set()

    async def wait_closed(self):
        await self.closed.wait()


class ReadTest(unittest.IsolatedAsyncioTestCase):
    async def test_local_scope_and_interruptions(self):
        self.assertEqual(await exercise(Stub), 52)

    def test_denial_spends_attachment_not_claim(self):
        class SinglePickup(Stub):
            picked = False

            def decision(self):
                if self.picked:
                    return None
                self.picked = True
                return self.value

        trial = Trial(SinglePickup, index=0, output=False)
        trial.details()
        trial.press()
        self.assertIsNone(trial.read.ticket)
        trial.read = ReadOnce(trial.screen, trial.owner, lambda: trial.now, trial.sink,
                              reviewed_cards=CARDS, verified_output=trial.screen.destination)
        trial.details()
        trial.press()
        trial.advance()
        self.assertFalse(trial.owner.used)
        self.assertEqual(trial.sink.requests, [])
        trial.unchanged()

    def test_leaving_read_focus_cannot_spend_later_ok(self):
        trial = Trial(Stub, index=0)
        trial.details()
        read = trial.read
        read.local("local", "down")
        self.assertEqual(read.phase, "read-once")
        read.local("local", "up")
        read.local("local", "ok", repeat=True)
        read.local("local", "ok")
        trial.press()
        trial.advance()
        self.assertFalse(trial.owner.used)
        self.assertFalse(trial.sink.requests)
        self.assertEqual(read.phase, "retired")
        trial.unchanged()

    def test_visual_only_and_late_results(self):
        legacy = Trial(lambda *_: None)
        legacy.details()
        legacy.press()
        self.assertIsNone(legacy.read.ticket)
        legacy.unchanged()
        for stage in STAGES:
            trial = Trial(Stub, index=0, deadline=31000)
            trial.start(stage)
            trial.now = 30000  # Core display expiry beats a later owner expiry.
            self.assertIsNone(trial.display())
            trial.advance()
            self.assertEqual(trial.read.phase, "retired")
            self.assertFalse(trial.sink.completed)

        trial = Trial(Stub, index=0)
        trial.start("writing")
        pending = trial.read.ticket
        trial.display("dismiss", {"id": trial.visual["id"], "revision": 1})
        trial.read.update(None, trial.screen.destination)
        trial.read.step(pending)
        self.assertIsNone(trial.display())
        self.assertEqual(len(trial.sink.writes), 1)
        self.assertTrue(trial.sink.flushed)

    def test_bad_or_spent_decision(self):
        for fault in ("copy", "index", "reason", "title", "route", "audience", "attempt", "spent", "late"):
            class Fault(Stub):
                def decision(self):
                    d = self.value
                    if fault == "copy":
                        return tuple(list(d))
                    if fault == "spent":
                        self.used = True
                    elif fault != "late":
                        values = list(d)
                        values[("attempt", "audience", "route", "index", "title", "reason").index(fault)] = {
                            "index": False, "reason": "x" * 201, "title": "Different"}.get(fault, object())
                        self.value = tuple(values)
                    return self.value

                def claim(self, value, now):
                    claimed = super().claim(value, now)
                    if fault == "late":
                        self.revoke()
                    return claimed

            trial = Trial(Fault, index=0)
            trial.details()
            trial.press()
            trial.advance()
            self.assertEqual(trial.sink.requests, [], fault)
            self.assertIsNone(trial.read.ticket)
            trial.unchanged()

    def test_failed_discard_does_not_replay(self):
        trial = Trial(Stub, index=0)
        trial.start("pending")
        trial.sink.prepare = Mock(side_effect=ValueError("Unsupported length"))
        trial.advance()
        trial.press()
        trial.advance()
        trial.sink.prepare.assert_called_once_with(*CARDS[0])
        self.assertTrue(trial.owner.used)
        self.assertFalse(trial.sink.writes)
        trial.unchanged()

        trial = Trial(Stub, index=0, private=True, headphones=True)
        trial.start("prepared")
        trial.sink.write = Mock(side_effect=OSError())
        trial.advance()
        trial.press()
        trial.advance()
        trial.sink.write.assert_called_once_with(trial.screen.destination)
        self.assertTrue(trial.sink.unknown)
        self.assertTrue(trial.sink.flushed)
        trial.unchanged()
