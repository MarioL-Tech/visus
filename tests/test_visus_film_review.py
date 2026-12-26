"""Adapter review deadlines only. No sockets, real time changes, Core or Relay."""
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "visus/companion"))
try:
    import films
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Requires companion dependencies") from exc


class Clock(asyncio.SelectorEventLoop):
    """Real tasks and timeout callbacks, but no I/O, self-pipe or sleeping."""
    CLOCK_BOOTTIME = 1
    elapsed = 800_000_000_000
    awake = 100
    utc = 1900000000000

    def __init__(self):
        super().__init__(selector=SimpleNamespace(select=self.poll, close=lambda: None))

    def _make_self_pipe(self):
        pass

    def _close_self_pipe(self):
        pass

    def poll(self, timeout):
        assert timeout == 0, "Unexpected wait"
        return []

    def time(self):
        return self.awake

    def clock_gettime_ns(self, kind):
        assert kind == self.CLOCK_BOOTTIME
        if self.elapsed is None:
            raise OSError("Unavailable")
        return self.elapsed

    def advance(self, ms, *, awake=False):
        self.elapsed += ms * 1_000_000
        self.utc += ms
        if awake:
            self.awake += ms / 1000


class Review(unittest.TestCase):
    def check(self, expected, *, grant=90, change=lambda stage, clock: None):
        clock = Clock()
        self.addCleanup(clock.close)
        origin = "https://tv.invalid"
        events = []
        receipts = []
        ids = iter(("3" * 32, "4" * 32))
        base = dict(v="atrium.films.draft1", target_id="1" * 32, pairing_id="2" * 32,
                    request_id="films-" + "3" * 32)
        delivery = dict(audience_id="4" * 32, delivery_id="5" * 16)

        @asynccontextmanager
        async def invitation():
            events.append("invite")
            change("invitation", clock)
            yield dict(origin=origin, expiresIn=grant, audience=[], token="")

        def dispatch():
            events.append("dispatch")
            return True

        async def broker(socket, link, target, tls, request):
            self.assertEqual(target, origin)
            return await request(1, invitation, dispatch)

        async def exchange(raw):
            message = json.loads(raw)
            events.append(message["type"])
            if message["type"] == "film.request":
                self.assertEqual(message, dict(base, type="film.request", mood=1))
                return json.dumps(dict(base, type="film.ready")).encode()
            self.assertEqual(message, dict(base, type="film.audience", browsers=[],
                                           audience_id=delivery["audience_id"]))
            change("review", clock)
            # Even a newly minted release cannot renew the adapter review.
            return json.dumps(dict(base, **delivery, type="film.release", expires_at_ms=clock.utc + 5000,
                                   cards=[dict(title="Moon", reason="A comedy.")])).encode()

        async def send(raw):
            receipts.append(json.loads(raw))

        at_gate = False

        def current(*args):
            nonlocal at_gate
            if at_gate:
                at_gate = False
                change("current", clock)
            return True

        class Session:
            async def __aenter__(self):
                nonlocal at_gate
                change("gate", clock)
                at_gate = True
                return self

            async def __aexit__(self, *args):
                pass

            @asynccontextmanager
            async def post(self, *args, **kwargs):
                events.append("post")
                change("issued", clock)
                await asyncio.sleep(0)
                yield SimpleNamespace(status=204)

        http = SimpleNamespace(ClientSession=lambda **kw: Session(), ClientTimeout=lambda **kw: None,
                               ClientError=OSError)
        channel = SimpleNamespace(current=current, exchange=exchange,
                                  send=send, wait_closed=asyncio.Event().wait)
        labels = films.actuarius.browser_labels

        def prepare(values):
            change("labels", clock)
            return labels(values)

        change("start", clock)
        with (patch.object(films, "time", clock),
              patch.object(films, "secrets", SimpleNamespace(token_hex=lambda n: next(ids))),
              patch.object(films.actuarius, "_broker", broker),
              patch.object(films.actuarius, "browser_labels", prepare),
              patch.object(films.actuarius, "aiohttp", http)):
            result = clock.run_until_complete(films.run_once(
                channel, origin=origin, target_id=base["target_id"], pairing_id=base["pairing_id"],
                now_ms=lambda: clock.utc))
        self.assertFalse(asyncio.all_tasks(clock))
        self.assertEqual(result, "accepted" if expected == "post" else "refused")
        sequence = ["film.request"]
        if expected != "no grant":
            sequence.append("invite")
        if expected in ("post", "receipt"):
            sequence.append("film.audience")
            self.assertEqual(receipts, [dict(base, **delivery, type="film.receipt", status=result)])
        else:
            self.assertEqual(receipts, [dict(base, type="film.cancel")])
        if expected == "post":
            sequence.extend(("dispatch", "post"))
        self.assertEqual(events, sequence)

    def test_original_limit(self):
        # Synchronous invitation/reply deliberately beat queued timeout callbacks.
        for grant, limit in ((90, 75000), (12, 12000)):
            for stage in ("invitation", "labels", "review"):
                for awake in (False, True):
                    for delay in (limit - 1, limit, limit + 1000):
                        with self.subTest(grant=grant, stage=stage, awake=awake, ms=delay):
                            def change(point, clock):
                                if point == stage:
                                    clock.advance(delay, awake=awake)
                            late = "receipt" if stage == "review" else "cancel"
                            self.check("post" if delay < limit else late, grant=grant, change=change)

    def test_dispatch_and_settlement(self):
        for stage, expected in (("gate", "receipt"), ("issued", "post")):
            def change(point, clock):
                if point == "review":
                    clock.advance(74999, awake=stage == "issued")
                if point == stage:
                    clock.advance(1 if stage == "gate" else 6000, awake=True)
            self.check(expected, change=change)

    def test_release_handoff(self):
        # A pause inside the last binding check can outlast the release
        # without consuming the whole review. No new release or UTC reset.
        for field in ("sleep", "elapsed", "awake", "utc"):
            for delay in (4999, 5000):
                with self.subTest(clock=field, ms=delay):
                    def change(point, clock):
                        if point != "current":
                            return
                        if field == "sleep":
                            clock.advance(delay)
                        elif field == "elapsed":
                            clock.elapsed += delay * 1_000_000
                        elif field == "awake":
                            clock.awake += delay / 1000
                        else:
                            clock.utc += delay
                    self.check("post" if delay < 5000 else "receipt", change=change)

    def test_unavailable_or_invalid(self):
        for stage, expected in (("start", "no grant"), ("invitation", "cancel"),
                                ("labels", "cancel"), ("review", "receipt"), ("gate", "receipt")):
            for value in (None, -1, True, 1.5):
                with self.subTest(stage=stage, value=value):
                    def change(point, clock):
                        if point == stage:
                            clock.elapsed = value
                        elif stage == "review" and point == "gate":
                            clock.elapsed = 801_000_000_000  # recovery does not repair bad evidence
                    self.check(expected, change=change)

    def test_regression(self):
        for field in ("awake", "elapsed"):
            for stage in ("labels", "review", "gate"):
                def change(point, clock):
                    if point == "invitation":
                        clock.advance(3000, awake=True)
                    if point == stage:
                        setattr(clock, field, getattr(clock, field) - 1)  # still after start
                self.check("cancel" if stage == "labels" else "receipt", change=change)
