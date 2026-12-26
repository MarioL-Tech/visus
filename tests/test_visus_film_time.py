"""In-memory TV film deadlines. No loop, sockets, real credentials or owner."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "visus/core"))
try:
    from aiohttp import web
    import overlays
    import server
    import transport
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Requires Core dependencies") from exc


def run(coro):
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("Unexpected asynchronous work")


class Clock:
    CLOCK_BOOTTIME = 1
    awake = 100
    elapsed = 800
    available = True
    arm_delay = 0

    def time(self):
        return self.awake

    monotonic = time

    def clock_gettime_ns(self, kind):
        assert kind == self.CLOCK_BOOTTIME
        if not self.available:
            raise OSError()
        return int(self.elapsed * 1_000_000_000)

    def advance(self, awake=0, asleep=0):
        self.awake += awake
        self.elapsed += awake + asleep

    def call_at(self, end, callback):
        self.advance(asleep=self.arm_delay)
        self.arm_delay = 0
        return Record(when=lambda: end, cancel=lambda: None, fire=callback)


class Counter:
    prepared = closed = False
    repeat = None
    grants = 0
    offers = moods = seconds = 0

    def __init__(self, clock, prepare=0, select=None, invite=None):
        self.clock, self.delay = clock, prepare
        self.select, self.invite = select, invite

    def can_prepare(self, request):
        return Record(ok=True)

    async def prepare(self, request):
        self.clock.advance(asleep=self.delay)

    async def close(self):
        self.closed = True

    async def __aiter__(self):
        self.offers += 1
        if self.select:
            self.select()
        if self.invite:
            self.invite()
            yield Record(data="invite")
            if self.repeat:
                self.repeat()
                yield Record(data="invite")

    async def send_json(self, data):
        if set(data) == {"mood"}:
            self.moods += 1
        else:
            assert set(data) == {"token", "origin", "audience", "expiresIn"}
            self.grants += 1
            self.seconds = data["expiresIn"]


class FilmTime(unittest.TestCase):
    def setUp(self):
        self.clock = clock = Clock()
        self.loop = Record(get_running_loop=lambda: clock)
        self.enterContext(patch.object(transport, "asyncio", self.loop))
        self.enterContext(patch.object(transport, "digest", lambda marker: marker))
        self.enterContext(patch.object(transport, "hmac", Record(compare_digest=lambda a, b: a is b)))
        for module in (transport, overlays, server):
            self.enterContext(patch.object(module, "time", clock))
            self.enterContext(patch.object(module, "secrets", Record(
                token_urlsafe=lambda n: object(), token_hex=lambda n: "fixture")))
        self.core = c = server.Core.__new__(server.Core)
        c.pairing = Record(origin=True, generation=0, devices={}, code="")
        c.assistant = transport.AssistantInvite(c.pairing)
        c.films = None
        c.photos = Record(phase="", snapshot=lambda: None, expire=lambda: None)
        c.media = Record(active="", spotify_pid=0, lock=Record(locked=lambda: False),
                         apps=Record(full_browser=False))
        c.power_deadline = 0
        c.remote_enabled = c.browser_starting = False
        c.favorites = lambda: []
        self.enterContext(patch.object(server.systeminfo, "preferences", lambda: {}))
        c.overlays = overlays.Overlays()
        c.handset = Record(menu_id=None)
        c.subscribers = {}
        app = transport.application(c, Record(iterdir=lambda: ()))
        self.post = next(r.handler for r in app.router.routes() if r.handler.__name__ == "assistant_picks")

    def local(self, action, **data):
        return run(self.core.handle("assistant." + action, data, True))

    def ask(self):
        return self.local("ask", id=self.core.films.id, mood=1)

    def session(self, **options):
        with patch.object(web, "WebSocketResponse", return_value=Counter(self.clock, **options)):
            return transport.FilmSession(self.core)

    def offered(self):
        session = self.core.films = self.session()
        session.id = "first"
        session.limit(90)
        return session

    def test_offer(self):
        for awake, asleep, count in ((.125, 10, 1), (.125, 89.75, 1), (.125, 89.875, 0),
                                     (.125, 91, 0), (90, 0, 0)):
            session = self.offered()
            self.clock.advance(awake, asleep)
            if count:
                self.ask()
                self.assertEqual(session.timer.when() - self.clock.time(), 210)
                session.finish()
            else:
                self.assertRaises(web.HTTPConflict, self.ask)
            self.assertEqual(session.ws.moods, count)
            self.assertIsNone(self.core.films)
        session = self.offered()
        self.clock.arm_delay = 90  # between the first check and mood handoff
        self.assertRaises(web.HTTPConflict, self.ask)
        self.assertEqual(session.ws.moods, 0)

    def test_link_upgrade(self):
        for delay, offers in ((10, 1), (89.875, 1), (90, 0), (91, 0)):
            marker = self.local("link")["link"]

            def select():
                self.assertFalse(self.core.assistant.key)
                self.clock.advance(asleep=89.875)  # offer starts after upgrade
                self.ask()

            session = self.session(prepare=delay, select=select)
            request = {"key": marker}
            run(session.serve(request, linked=True))
            self.assertEqual((session.ws.offers, session.ws.moods), (offers, offers))
            self.assertRaises(web.HTTPUnauthorized, run, self.session().serve(request, linked=True))
        marker = self.local("link")["link"]
        self.clock.advance(asleep=90)
        self.assertRaises(web.HTTPUnauthorized, run, self.session().serve({"key": marker}, linked=True))

    def test_selection(self):
        for awake, asleep, cap in ((.125, 10, 90), (.125, 129.875, 80), (.125, 130, 79),
                                   (.125, 208.875, 1), (.125, 209, 0), (.125, 209.875, 0),
                                   (.125, 211, 0), (130, 0, 80), (210, 0, 0)):
            session = self.session(select=self.ask, invite=lambda: self.clock.advance(awake, asleep))
            run(session.serve(None))
            self.assertEqual((session.ws.moods, session.ws.seconds), (1, cap))

        def late():
            self.clock.advance(asleep=209)
            self.clock.arm_delay = 1  # expires while setting up grant handoff

        session = self.session(select=self.ask, invite=late)
        run(session.serve(None))
        self.assertEqual(session.ws.seconds, 0)

    def test_clock_loss_cannot_reopen_invite(self):
        def lose_clock():
            assistant = self.core.assistant
            marker = assistant.key
            self.clock.available = False
            self.assertRaises(web.HTTPUnauthorized, assistant.check, marker)
            self.clock.available = True
            self.assertRaises(web.HTTPUnauthorized, assistant.check, marker)

        session = self.session(select=self.ask, invite=lambda: None)
        session.ws.repeat = lose_clock
        run(session.serve(None))
        self.assertEqual(session.ws.grants, 1)
        self.assertIsNone(self.core.films)

    def test_idle_checks(self):
        for action in ("invite", "link"):
            for unlinked in (True, False):
                def start():
                    if unlinked:
                        run(self.session().serve(None))
                    else:
                        self.local("link", ifIdle=True)

                self.local(action)
                self.clock.advance(.125, 10)
                self.assertRaises(web.HTTPConflict, start)
                self.clock.advance(asleep=79.875)
                start()
                self.local("cancel")
                old = self.local(action)[action if action == "link" else "token"]
                self.clock.available = False
                self.assertRaises(transport.ClockUnavailable, start)
                self.clock.available = True
                self.assertRaises(web.HTTPUnauthorized, self.core.assistant.check, old, link=action == "link")

    def test_acceptance(self):
        async def submit():
            self.clock.advance(asleep=delay)
            return {"cards": [{"title": "Snow Moon", "reason": "A gentle mystery."}]}

        class Request(dict):
            content_type = "application/json"

            async def json(self):
                return await submit()

        original = server.assistant_row

        def validate(data):
            row = original(data)
            self.clock.advance(asleep=validation)
            return row

        for selected in (False, True):
            lifetime = 80 if selected else 90
            for delay, validation in ((lifetime, 0), (10, lifetime - 10), (10, lifetime - 10.125)):
                if selected:
                    session = self.offered()
                    self.ask()
                    self.clock.advance(asleep=130)
                    grant = self.core.assistant.issue(selection=session)
                    session.arm(self.core.assistant.deadline, self.core.assistant.until_ns)
                else:
                    grant = self.local("invite")
                self.assertEqual(grant["expiresIn"], lifetime)
                request = Request(key=grant["token"])
                with patch.object(server, "assistant_row", validate):
                    if delay + validation < lifetime:
                        self.assertEqual(run(self.post(request)).status, 204)
                        self.assertTrue(self.core.overlays.current)
                        self.assertRaises(web.HTTPUnauthorized, run, self.post(request))
                        self.core.overlays = overlays.Overlays()
                    else:
                        self.assertRaises(web.HTTPUnauthorized, run, self.post(request))
                        self.assertIsNone(self.core.overlays.current)
                self.local("cancel")

    def test_watch_projection(self):
        c = self.core
        app = transport.application(c, None, local=True)
        watch = next(r.handler for r in app.router.routes() if r.resource.canonical == "/api/v1/watch")
        for replace in (False, True):
            first = self.offered()
            rows = []
            paired = asyncio.Queue()
            c.subscribers[paired] = False

            async def receive(item, timeout):
                message = await item
                if message["event"] == "snapshot":
                    # The initial snapshot and a queued delta for A are now
                    # both obsolete. An old quiet clear cannot dismiss B.
                    c.emit("films", private=True, filmOffer=first.id)
                    self.clock.advance(.125, 89.875)
                    if replace:
                        first.finish(quiet=True)
                        second = self.offered()
                        second.id = "second"
                        first.timer.fire()
                        c.emit("films", private=True, filmOffer=second.id)
                return message

            async def write(data):
                row = json.loads(data)
                if row["event"] == "snapshot":
                    c.emit("barrier", private=True)
                if row["event"] == "barrier":
                    raise ConnectionError
                rows.append(row)

            async def prepare(request):
                pass

            self.loop.Queue = asyncio.Queue
            self.loop.wait_for = receive
            self.loop.CancelledError = asyncio.CancelledError
            self.loop.TimeoutError = TimeoutError
            with patch.object(web, "StreamResponse", return_value=Record(prepare=prepare, write=write)):
                run(watch(Record(path="/api/v1/watch")))
            self.assertTrue(paired.empty())
            del c.subscribers[paired]
            expected = "second" if replace else ""
            self.assertEqual(rows[0]["filmOffer"], expected)
            self.assertNotIn("filmQuiet", rows[0])
            self.assertEqual(rows[1:], [{"event": "films", "filmOffer": expected, **(
                {} if replace else {"filmQuiet": False})}])
            self.assertEqual(run(c.snapshot())["filmOffer"], expected)
            self.local("cancel")

    def test_stop_and_busy(self):
        c = self.core
        session = self.offered()
        self.assertRaises(web.HTTPForbidden, run, c.handle(
            "assistant.ask", dict(id=session.id, mood=1), False))
        c.media.lock.locked = lambda: True
        self.assertRaises(web.HTTPConflict, self.ask)
        self.assertEqual(session.ws.moods, 0)
        c.media.lock.locked = lambda: False
        self.ask()
        queue = asyncio.Queue()
        c.subscribers[queue] = True
        self.clock.advance(asleep=10)
        c.media.lock.locked = lambda: True
        run(c.handle("handset.press", {"button": "stop"}, True))
        self.assertEqual(queue.get_nowait(), {"event": "films", "filmOffer": "", "filmQuiet": True})
        self.assertIsNone(c.films)
        self.assertEqual(session.ws.moods, 1)

    def test_housekeeping(self):
        class NextIteration(Exception):
            pass

        c = self.core
        c.photos.expire = lambda: None
        c.media.apps.report_signin_exit = lambda: None
        c.media.apps.navigation = c.media.player = c.media.held = None
        c.last_active, c.last_spotify = "", 0

        async def pause(_):
            raise NextIteration

        with patch.object(server, "asyncio", Record(sleep=pause)):
            for fault in (False, True):
                session = self.offered()
                self.ask()
                old = c.assistant.issue(selection=session)["token"]
                session.arm(c.assistant.deadline, c.assistant.until_ns)
                self.clock.advance(asleep=10)
                self.assertRaises(NextIteration, run, c.poll())
                self.assertIs(c.films, session)
                self.clock.available = not fault
                if not fault:
                    self.clock.advance(asleep=80)
                self.assertRaises(NextIteration, run, c.poll())
                self.clock.available = True
                self.assertIsNone(c.films)
                self.assertRaises(web.HTTPUnauthorized, c.assistant.check, old)
                self.assertRaises(NextIteration, run, c.poll())
