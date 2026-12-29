"""Exercise the actual API on temporary Unix and loopback TLS sockets."""
import asyncio
from contextlib import asynccontextmanager
import io
import ipaddress
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import unittest
import zlib
from unittest.mock import ANY, AsyncMock, Mock, patch

VISUS = Path(__file__).resolve().parents[1] / "visus"
sys.path.insert(0, str(VISUS / "core"))
try:
    import aiohttp
    from aiohttp import web
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Requires aiohttp") from exc
from server import Core
from media import resolve_file
from transport import application, overlay_event, tls_config
sys.path.insert(0, str(VISUS / "companion"))
import actuarius


class CoreTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name, XDG_DATA_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.core = Core(self.root, self.root)
        self.pair = self.core.pairing
        self.addAsyncCleanup(self.core.media.home)

    async def runner(self, local):
        runner = web.AppRunner(application(self.core, VISUS / "remote", local), shutdown_timeout=.1)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        return runner

    async def phone_view(self):
        with patch("server.run", return_value="Volume: 0.40"):
            return (await self.core.handle("remote.state", {}, False))["mediaView"]

    async def phone_media(self, command, view=None):
        if view is None:
            view = await self.phone_view()
        return await self.core.handle("remote.media", {"command": command, "mediaView": view}, False)

    async def test_interrupted_pairing_image(self):
        self.pair.origin = "https://visus.test"
        for outcome in ("cancel", "replace", "expire", "failed", "empty", "interrupted", "fresh"):
            with self.subTest(outcome=outcome), patch("transport.asyncio.create_subprocess_exec") as spawn:
                proc = spawn.return_value
                proc.returncode = int(outcome == "failed")

                async def encode(_):
                    if outcome == "cancel":
                        await self.pair.local("cancel")
                    elif outcome == "replace":
                        self.pair.issue()
                    elif outcome == "expire":
                        self.pair.expiry = 0
                    elif outcome == "interrupted":
                        raise asyncio.CancelledError
                    return (b"" if outcome == "empty" else b"png"), None

                proc.communicate.side_effect = encode
                if outcome == "fresh":
                    image = await self.pair.local("pair")
                    self.assertFalse(image["check"])
                    self.assertTrue(image["image"].startswith("data:image/png;base64,"))
                else:
                    error = asyncio.CancelledError if outcome == "interrupted" else RuntimeError
                    with self.assertRaises(error):
                        await self.pair.local("pair")
                if outcome in ("replace", "fresh"):
                    self.assertTrue(self.pair.code)
                    await self.pair.local("cancel")
                self.assertFalse(self.pair.code)
                self.assertFalse(self.pair.devices)

    async def test_connection_qr_has_no_pairing_authority(self):
        self.pair.origin = "https://visus.test"
        with self.assertRaises(web.HTTPForbidden):
            await self.core.handle("remote.check", {}, False)
        with patch("transport.asyncio.create_subprocess_exec") as spawn:
            spawn.return_value.returncode = 0
            spawn.return_value.communicate.return_value = (b"png", None)
            reply = await self.core.handle("remote.check", {}, True)
            self.assertTrue(reply["check"])
            spawn.return_value.communicate.assert_awaited_once_with(b"https://visus.test/connection-check")
        self.assertFalse(self.pair.code)
        self.assertFalse(self.pair.devices)

    @unittest.skipUnless(shutil.which("openssl"), "Requires openssl")
    async def test_assistant_invite(self):
        endpoint = "/api/v1/assistant/picks"
        row = {"cards": [{"title": "Snow Moon", "reason": "A quiet evening."}]}
        async with await self.tls_client() as client:
            async def invite():
                grant = await self.core.handle("assistant.invite", {}, True)
                self.assertEqual(grant["expiresIn"], 90)
                client.headers["Authorization"] = "Bearer " + grant["token"]

            async def send(payload=row):
                return await client.post(endpoint, json=payload)

            self.assertEqual((await send()).status, 401)
            self.pair.issue()
            client.headers["Authorization"] = "Bearer " + self.pair.redeem(self.pair.code)
            self.assertEqual((await send()).status, 401)
            for name in ("assistant.invite", "assistant.cancel"):
                self.assertEqual((await client.post("/api/v1/action", json={"action": name})).status, 403)
            saved = self.pair.path.read_bytes()
            await invite()
            old = client.headers["Authorization"]
            await invite()
            self.assertEqual((await client.post(endpoint, json=row, headers={"Authorization": old})).status, 401)
            self.assertEqual((await client.get("/api/v1/events")).status, 401)
            self.assertEqual((await client.post("/api/v1/action", json={"action": "remote.state"})).status, 401)
            self.assertEqual((await client.post("/api/v1/photo/offer", json={})).status, 401)
            self.assertEqual((await client.post(endpoint, json=row, headers={"Origin": "https://other.test"})).status, 403)
            await self.core.handle("assistant.cancel", {}, True)
            self.assertEqual((await send()).status, 401)
            # Simulate the owner cancelling between auth and JSON decoding.
            await invite()
            read_json = web.Request.json

            async def cancel_during_read(request):
                await self.core.handle("assistant.cancel", {}, True)
                return await read_json(request)

            with patch.object(web.Request, "json", cancel_during_read):
                self.assertEqual((await send()).status, 401)
            await invite()
            self.core.assistant.deadline = 0
            self.assertEqual((await send()).status, 401)
            await invite()
            for invalid in ({"cards": []}, {"cards": row["cards"] * 5}, {**row, "action": "app.launch"},
                            {"cards": [{"title": "Title", "asset": "https://example.org"}]},
                            {"cards": [{"title": "Title", "provider": "Netflix"}]},
                            {"cards": [{"title": "Title", "reason": "a" * 201}]}):
                self.assertEqual((await send(invalid)).status, 400)
            self.assertIsNone(self.core.overlays.current)
            self.core.photos.open()
            self.assertEqual((await send()).status, 409)
            self.core.photos.close()
            self.pair.issue()
            self.assertEqual((await send()).status, 409)
            self.pair.code = ""
            self.core.overlay("show", {"type": "confirmation", "text": "Test"})
            self.assertEqual((await send()).status, 409)
            self.assertEqual(self.core.overlays.current["text"], "Test")
            self.core.overlay("dismiss", {"id": self.core.overlays.identifier, "revision": 1})
            replies = await asyncio.gather(send(), send())
            self.assertEqual(sorted(r.status for r in replies), [204, 401])
            shown = self.core.overlays.current
            self.assertEqual(shown["type"], "picks")
            self.assertEqual(shown["components"][0]["text"], "Snow Moon")
            self.assertEqual(shown["components"][0]["detail"], "Availability unknown")
            self.assertEqual(self.pair.path.read_bytes(), saved)

    async def test_queued_private_transfer(self):
        sock = str(self.root / "watch.sock")
        await web.UnixSite(await self.runner(True), sock).start()
        receiver = self.core.photos
        self.addCleanup(receiver.close)
        async with aiohttp.ClientSession("http://localhost", connector=aiohttp.UnixConnector(path=sock)) as owner:
            async with owner.ws_connect("/api/v1/events") as tv:
                self.assertIsNone((await tv.receive_json(timeout=2))["photo"])
                receiver.open()
                offer = receiver.offer("sender", "fixture", {"width": 1, "height": 1})
                receiver.approve(offer["id"])
                receiver.append("sender", offer["id"], 0, bytes(3))
                shown = receiver.snapshot()
                self.assertIn("source", shown)
                self.assertEqual((await tv.receive_json(timeout=2))["photo"], shown)
                # Simulate both a delayed publication and an old initial snapshot.
                self.core.emit("photo", private=True, photo=shown)
                self.core.emit("snapshot", private=True, photo=shown, active="")
                receiver.close()
                receiver.open()
                waiting = receiver.snapshot()
                self.core.emit("heartbeat")
                while True:
                    event = await tv.receive_json(timeout=2)
                    if event["event"] == "heartbeat":
                        break
                    self.assertIn(event.get("photo"), (None, waiting))
                    if event["event"] == "snapshot":
                        self.assertEqual(event["active"], "")
                self.assertEqual(receiver.snapshot(), waiting)

    async def test_private_film_footer(self):
        sock = str(self.root / "watch.sock")
        await web.UnixSite(await self.runner(True), sock).start()
        async with await self.tls_client() as phone, aiohttp.ClientSession(
            "http://localhost", connector=aiohttp.UnixConnector(path=sock)
        ) as owner:
            self.pair.issue()
            phone.headers["Authorization"] = "Bearer " + self.pair.redeem(self.pair.code)
            async with (phone.ws_connect("/api/v1/events") as browser,
                        owner.ws_connect("/api/v1/events") as local,
                        owner.get("/api/v1/watch") as tv):
                async def watch():
                    return json.loads(await asyncio.wait_for(tv.content.readline(), 2))

                self.assertNotIn("filmQuiet", await watch())
                self.assertNotIn("filmQuiet", await local.receive_json(timeout=2))
                for action in ("loss", "back", "stop", "phone-stop", "picks"):
                    async with owner.ws_connect("/api/v1/assistant/films") as broker:
                        offer = (await watch())["filmOffer"]
                        self.assertEqual(await local.receive_json(timeout=2), {"event": "films", "filmOffer": offer})
                        await self.core.handle("assistant.ask", {"id": offer, "mood": 1}, True)
                        self.assertEqual(await broker.receive_json(timeout=2), {"mood": 1})
                        # A delayed private clear cannot silence a different live request.
                        self.core.emit("films", private=True, filmOffer="", filmQuiet=True)
                        self.core.emit("barrier", private=True)
                        self.assertEqual(await watch(), {"event": "barrier"})
                        self.assertEqual(await local.receive_json(timeout=2), {"event": "barrier"})
                        if action == "back":
                            await self.core.handle("assistant.withdraw", {"id": offer}, True)
                        elif action == "stop":
                            await self.core.handle("handset.press", {"button": "stop"}, True)
                        elif action == "phone-stop":
                            with patch("server.run", return_value="Volume: 0.40"):
                                state = await (await phone.post("/api/v1/action", json={"action": "remote.state"})).json()
                            self.assertEqual(set(state), {"active", "background", "mediaView", "volume",
                                                          "confirmPower", "deviceId"})
                            for name, view in (("media.control", state["mediaView"]), ("remote.media", "stale")):
                                refused = await phone.post("/api/v1/action", json={
                                    "action": name, "data": {"command": "stop", "mediaView": view}})
                                self.assertEqual(refused.status, 409)
                                reason = await refused.json()
                                self.assertEqual(set(reason), {"error"})
                                self.assertNotIn(offer, reason["error"])
                                self.assertNotIn(state["mediaView"], reason["error"])
                                self.assertIsNotNone(self.core.films)
                            response = await phone.post("/api/v1/action", json={
                                "action": "remote.media", "data": {"command": "stop", "mediaView": state["mediaView"]}})
                            self.assertEqual(await response.json(), {"ok": True})
                        elif action == "picks":
                            self.core.present_picks({"cards": [{"title": "Snow Moon", "reason": "A comedy."}]})
                        if action != "loss":
                            self.assertEqual((await broker.receive(timeout=2)).type, aiohttp.WSMsgType.CLOSE)
                    cleared = await watch()
                    self.assertEqual(await local.receive_json(timeout=2), {"event": "films", "filmOffer": ""})
                    self.assertEqual(cleared["filmOffer"], "")
                    self.assertIs(cleared.get("filmQuiet", False), action != "loss")
                    self.assertNotIn("filmQuiet", await self.core.snapshot())
                # Only the actual Picks row is public, never the film events.
                self.core.emit("barrier")
                for receive in (watch, lambda: browser.receive_json(timeout=2), lambda: local.receive_json(timeout=2)):
                    event = await receive()
                    self.assertEqual(event["layers"]["overlay"]["type"], "picks")
                    self.assertNotIn("filmQuiet", json.dumps(event))
                    self.assertEqual(await receive(), {"event": "barrier"})

    @patch("overlays.time")
    async def test_picks_elapsed_lifetime(self, clock):
        boot = 800_000_987_654
        queue = asyncio.Queue()
        self.core.subscribers[queue] = True
        layers = self.core.overlays

        def advance(awake, asleep):
            clock.monotonic.return_value = 100 + awake / 1000
            clock.clock_gettime_ns.return_value = boot + (awake + asleep) * 1_000_000

        for awake, asleep, left in ((125, 0, 29875), (125, 10000, 19875), (125, 29775, 100),
                                   (125, 29875, 0), (125, 31000, 0), (30000, 0, 0), (31125, 0, 0)):
            advance(0, 0)
            self.core.present_picks({"cards": [{"title": "Snow Moon", "reason": "A comedy."}]})
            original = queue.get_nowait()
            snapshot = await self.core.snapshot()
            ref = {"id": layers.identifier, "revision": 1}
            event = dict(ref, component="pick0")
            advance(awake, asleep)
            self.assertEqual(layers.focused, bool(left))
            for message in (original, snapshot, await self.core.snapshot()):
                before = json.dumps(message)
                private = overlay_event(layers, message, watch=True)["layers"]
                public = overlay_event(layers, message, watch=False)["layers"]
                self.assertEqual(before, json.dumps(message))
                self.assertEqual(set(public), {"overlay"})
                self.assertEqual(private["overlay"], public["overlay"])
                if left:
                    self.assertEqual(private["picksUntilBootMs"], 830000)
                    self.assertEqual(private["overlay"]["remainingMs"], left)
                else:
                    self.assertIsNone(private["overlay"])
                    self.assertNotIn("Snow Moon", json.dumps(private))
                    self.assertNotIn("picksUntilBootMs", private)
            if left:
                self.assertEqual(self.core.overlay("event", event)["event"], event)
                queue.get_nowait()
                self.core.overlay("dismiss", ref)
                queue.get_nowait()
            else:
                with self.assertRaises(ValueError):
                    self.core.overlay("event", event)

        # A local More is actionable only on its own live revision.
        advance(0, 0)
        row = dict(type="picks", focus=True, duration=1500, components=[
            dict(kind="recommendation", id="film", text="Snow Moon"),
            dict(kind="button", id="more", text="More")])
        result = self.core.overlay("show", row)
        posted = json.dumps(result)
        ref = dict(id=layers.identifier, revision=1)
        selected = dict(ref, component="more")
        advance(125, 1275)
        live = overlay_event(layers, queue.get_nowait(), watch=True)["layers"]
        self.assertEqual(live["picksUntilBootMs"], 801500)
        self.assertEqual(json.dumps(result), posted)
        self.assertEqual(self.core.overlay("event", selected)["event"], selected)
        queued = queue.get_nowait()
        self.core.overlay("update", dict(ref, patch={"duration": 90000}))
        fresh = queue.get_nowait()
        advance(125, 1375)
        stale = overlay_event(layers, queued, watch=True)["layers"]
        self.assertEqual(stale, {"overlay": None, "event": selected, "retiredPicks": ref})
        self.assertEqual(overlay_event(layers, queued, watch=False)["layers"],
                         {"overlay": None, "event": selected})
        self.assertEqual(overlay_event(layers, fresh, watch=True)["layers"]["picksUntilBootMs"], 891400)
        with self.assertRaises(ValueError):
            self.core.overlay("event", selected)
        ref["revision"] = 2
        self.assertEqual(self.core.overlay("dismiss", ref), {"overlay": None})
        dismissed = queue.get_nowait()
        self.core.overlay("show", row)
        self.assertEqual(overlay_event(layers, dismissed, watch=True)["layers"],
                         {"overlay": None, "retiredPicks": ref})
        self.assertEqual(overlay_event(layers, dismissed, watch=False),
                         {"event": "overlay", "layers": {"overlay": None}})
        successor = dict(id=layers.identifier, revision=1)
        advance(125, 2875)
        for action, data in (("event", dict(successor, component="more")),
                             ("update", dict(successor, patch={"duration": 90000})), ("dismiss", successor)):
            with self.assertRaises(ValueError):
                self.core.overlay(action, data)
        self.core.overlay("show", {"type": "confirmation", "text": "Test?"})
        advance(250, 35000)
        self.assertTrue(layers.focused)
        self.assertEqual(self.core.overlay("status", {})["overlay"]["remainingMs"], 29875)

    @patch("overlays.time")
    async def test_queued_film_rows(self, clock):
        clock.monotonic.return_value = 100
        clock.clock_gettime_ns.return_value = 800_000_000_000
        sock = str(self.root / "watch.sock")
        await web.UnixSite(await self.runner(True), sock).start()
        row = {"cards": [{"title": "Snow Moon", "reason": "A quiet evening."}]}
        async with await self.tls_client() as phone, aiohttp.ClientSession(
            "http://localhost", connector=aiohttp.UnixConnector(path=sock)
        ) as owner:
            self.pair.issue()
            phone.headers["Authorization"] = "Bearer " + self.pair.redeem(self.pair.code)
            async with phone.ws_connect("/api/v1/events") as browser, owner.ws_connect("/api/v1/events") as tv:
                self.assertEqual((await tv.receive_json(timeout=2))["event"], "snapshot")
                # Both events are queued. Simulate time passing before
                # either subscriber can start writing to its socket.
                self.core.present_picks(row)
                clock.clock_gettime_ns.return_value += 31_000_000_000
                for stream in (tv, browser):
                    expired = await stream.receive_json(timeout=2)
                    self.assertIsNone(expired["layers"]["overlay"])
                    self.assertNotIn("Snow Moon", json.dumps(expired))

                self.core.present_picks(row)
                clock.clock_gettime_ns.return_value += 25_000_000_000
                for stream in (tv, browser):
                    public = (await stream.receive_json(timeout=2))["layers"]
                    self.assertEqual(set(public), {"overlay"})
                    current = public["overlay"]
                    self.assertEqual(current["components"][0]["text"], "Snow Moon")
                    self.assertTrue(0 < current["remainingMs"] <= 5000)
                ref = {"id": current["id"], "revision": 1}
                selected = {**ref, "component": "pick0"}
                self.core.overlay("event", selected)
                self.core.overlay("update", {**selected, "patch": {"text": "Orange Sun"}})
                for stream in (tv, browser):
                    stale = (await stream.receive_json(timeout=2))["layers"]
                    self.assertEqual(stale, {"overlay": None, "event": selected})
                    fresh = (await stream.receive_json(timeout=2))["layers"]["overlay"]
                    self.assertEqual(fresh["revision"], 2)
                    self.assertEqual(fresh["components"][0]["text"], "Orange Sun")

    async def test_assistant_audience(self):
        async with await self.tls_client() as client:
            async def invite():
                grant = await self.core.handle("assistant.invite", {}, True)
                client.headers["Authorization"] = "Bearer " + grant["token"]
                self.assertEqual(grant["origin"], self.pair.origin)
                return grant["audience"]

            async def refused():
                row = {"cards": [{"title": "Snow Moon", "reason": "A quiet evening."}]}
                reply = await client.post("/api/v1/assistant/picks", json=row)
                self.assertEqual(reply.status, 401)
                self.assertIsNone(self.core.overlays.current)

            self.assertEqual(await invite(), [])
            read_json = web.Request.json

            async def pair_during_read(request):
                self.pair.issue()
                self.pair.redeem(self.pair.code)
                return await read_json(request)

            with patch.object(web.Request, "json", pair_during_read):
                await refused()
            device, = await invite()
            self.pair.revoke_one({"id": device})
            await refused()
            await invite()
            self.pair.issue()
            self.pair.redeem(self.pair.code)
            await self.pair.local("revoke")
            await refused()  # Even though the set is empty again.

    @unittest.skipUnless(shutil.which("openssl"), "Requires openssl")
    async def test_private_actuarius_preview(self):
        async with await self.tls_client():
            tls = ssl.create_default_context(cafile=str(self.root / "cert"))
            self.pair.issue()
            self.pair.redeem(self.pair.code)
            device, = (await self.pair.local("status"))["devices"]
            cards = [{"title": "Snow Moon", "reason": "A quiet evening."}]
            reply = json.dumps({"cards": cards})

            async def turn(body):
                self.assertEqual(set(body), {"request_id", "message"})
                self.assertIn("Unwind", body["message"])
                self.assertIn("gentle comedy", body["message"])
                self.assertNotIn(device["id"], body["message"])
                self.assertFalse(self.core.assistant.key)
                return "settled", dict(body, state="succeeded", reply=reply,
                                       replies=[dict(bot_id="a", name="Actuarius", text=reply)])

            @asynccontextmanager
            async def invitation():
                grant = await self.core.handle("assistant.invite", {}, True)
                try:
                    yield grant
                finally:
                    await self.core.handle("assistant.cancel", {}, True)

            async def attempt(review, transport=turn):
                return await actuarius.recommend("Unwind", "gentle comedy", turn=transport,
                    origin=self.pair.origin, tls=tls, invitation=invitation, review=review)

            deny = AsyncMock(return_value=False)
            for event, change in [("delta", {}), ("snapshot", {}), ("settled", {"state": "cancelled"}),
                                  ("settled", {"request_id": "old"}), ("settled", {"replies": []})]:
                async def invalid(body):
                    _, result = await turn(body)
                    return event, {**result, **change}
                with self.assertRaises(ValueError):
                    await attempt(deny, invalid)
            deny.assert_not_awaited()
            self.assertEqual(await attempt(deny), "declined")
            preview, = deny.await_args.args
            self.assertEqual(preview.paired_browsers, (device["id"],))
            self.assertEqual(preview.cards, (("Snow Moon", "A quiet evening."),))
            self.assertEqual(preview.origin, self.pair.origin)
            self.assertIsNone(self.core.overlays.current)

            async def changed(_):
                self.pair.revoke_one({"id": device["id"]})
                return True

            self.assertEqual(await attempt(changed), "refused")
            self.assertIsNone(self.core.overlays.current)
            self.assertEqual(await attempt(AsyncMock(return_value=True)), "accepted")
            shown, = self.core.overlays.current["components"]
            self.assertEqual((shown["text"], shown["reason"]), preview.cards[0])
            # A newly paired browser must not read the previous audience's row.
            with self.assertRaises(ValueError):
                await self.core.handle("remote.pair", {}, True)
            self.assertFalse(self.pair.code)

    def test_actuarius_payload(self):
        for reply in ['{"cards":[],"approved":true}', '{"cards":[],"cards":[{"title":"X","reason":"Y"}]}',
                      '{"cards":[{"title":"X","reason":"Y","action":"play"}]}',
                      '{"cards":[{"title":"X","reason":"line\\nbreak"}]}', 'not JSON', '[' * 8192]:
            with self.assertRaises(ValueError):
                actuarius.suggestions(reply)

    async def test_film_broker(self):
        path = "/api/v1/assistant/films"
        sock = str(self.root / "film.sock")
        await web.UnixSite(await self.runner(True), sock).start()
        private, phone = asyncio.Queue(), asyncio.Queue()
        self.core.subscribers.update({private: True, phone: False})
        async with aiohttp.ClientSession("http://localhost", connector=aiohttp.UnixConnector(path=sock)) as owner:
            async def offer():
                return (await asyncio.wait_for(private.get(), 2))["filmOffer"]

            async def http(name, data):
                return await owner.post("/api/v1/action", json={"action": name, "data": data})

            self.assertEqual((await owner.get(path)).status, 409)
            async with await self.tls_client() as sender:
                self.pair.issue()
                sender.headers["Authorization"] = "Bearer " + self.pair.redeem(self.pair.code)
                self.assertEqual((await sender.get(path)).status, 404)
                with patch("transport.same_user", return_value=False):
                    self.assertEqual((await owner.get(path)).status, 403)
                async with owner.ws_connect(path) as broker:
                    first = await offer()
                    self.assertTrue(first)
                    self.assertEqual((await owner.get(path)).status, 409)
                    self.assertEqual((await http("assistant.invite", {})).status, 409)
                    for action in ("assistant.ask", "assistant.withdraw"):
                        with self.assertRaises(web.HTTPForbidden):
                            await self.core.handle(action, {"id": first, "mood": 1}, False)
                    for data in ({"id": first, "mood": True}, {"id": first, "mood": 4},
                                 {"id": first, "mood": 1, "prompt": "not allowed"}):
                        self.assertEqual((await http("assistant.ask", data)).status, 400)
                    ask = {"id": first, "mood": 1}
                    self.pair.issue()
                    self.assertEqual((await http("assistant.ask", ask)).status, 409)
                    self.pair.code = ""
                    self.assertEqual((await http("assistant.ask", ask)).status, 200)
                    self.assertEqual(await broker.receive_json(timeout=2), {"mood": 1})
                    self.assertEqual((await http("assistant.ask", ask)).status, 409)
                    self.assertFalse(self.core.assistant.key)
                    await broker.send_str("invite")
                    grant = await broker.receive_json(timeout=2)
                    self.assertTrue(phone.empty())
                    self.assertEqual((await http("assistant.withdraw", {"id": first})).status, 200)
                    self.assertEqual(await offer(), "")
                    sender.headers["Authorization"] = "Bearer " + grant["token"]
                    reply = await sender.post("/api/v1/assistant/picks", json={"cards": [
                        {"title": "Snow Moon", "reason": "A gentle mystery."}]})
                    self.assertEqual(reply.status, 401)
                async with owner.ws_connect(path) as broker:
                    second = await offer()
                    self.assertNotEqual(first, second)
                    self.assertEqual((await http("assistant.withdraw", {"id": first})).status, 409)
                    self.assertEqual((await http("assistant.ask", ask)).status, 409)
                    await broker.send_str("invite")  # cannot skip TV selection
                    self.assertEqual(await offer(), "")
                    self.assertFalse(self.core.assistant.key)
                async with owner.ws_connect(path) as broker:
                    third = await offer()
                    await http("assistant.ask", {"id": third, "mood": 3})
                    self.assertEqual(await broker.receive_json(timeout=2), {"mood": 3})
                    # Simulate a slow turn with only 20 seconds left.
                    self.core.films.limit(20)
                    cutoff = self.core.films.timer.when()
                    await broker.send_str("invite")
                    late = await broker.receive_json(timeout=2)
                    self.assertTrue(0 < late["expiresIn"] <= 20)
                    self.assertLessEqual(self.core.films.timer.when(), cutoff)
                    self.assertLessEqual(self.core.assistant.deadline, cutoff)
                self.assertEqual(await offer(), "")
                self.assertFalse(self.core.assistant.key)
                async with owner.ws_connect(path):
                    expired = await offer()
                    self.core.films.limit(0)
                    self.assertEqual(await offer(), "")
                    self.assertEqual((await http("assistant.ask", {"id": expired, "mood": 0})).status, 409)
                async with owner.ws_connect(path) as broker:
                    expired = await offer()
                    # The deadline has passed but the event loop hasn't
                    # run the timer callback. Don't renew a stale offer.
                    self.core.films.limit(0)
                    with self.assertRaises(web.HTTPConflict):
                        await self.core.handle("assistant.ask", {"id": expired, "mood": 2}, True)
                    self.assertIsNone(self.core.films)
                    self.assertEqual(await offer(), "")
                    self.assertEqual((await broker.receive(timeout=2)).type, aiohttp.WSMsgType.CLOSE)
                self.assertTrue(phone.empty())

    async def test_film_focus_handoff(self):
        async with await self.tls_client() as client:
            for reason in ("menu", "home", "settings", "photo", "dialog", "stop", "phone-stop", "notice"):
                with self.subTest(reason=reason):
                    link = await self.core.handle("assistant.link", {}, True)
                    headers = {"Authorization": "Bearer " + link["link"]}
                    async with client.ws_connect("/api/v1/assistant/link", headers=headers) as broker:
                        request = {"id": self.core.films.id, "mood": 1}
                        await self.core.handle("assistant.ask", request, True)
                        self.assertEqual(await broker.receive_json(timeout=2), {"mood": 1})
                        await broker.send_str("invite")
                        grant = await broker.receive_json(timeout=2)
                        if reason == "menu":
                            self.core.handset.menu()
                            self.core.handset.menu()
                        elif reason == "home":
                            with patch("apps.Apps._status", return_value={}):
                                await self.core.handle("app.home", {}, True)
                        elif reason == "settings":
                            self.core.emit("smart-home", private=True)
                        elif reason == "stop":
                            await self.core.handle("handset.press", {"button": "stop"}, True)
                        elif reason == "phone-stop":
                            media = self.core.media
                            browser = Mock(pid=4242, returncode=None)
                            with (patch.object(media, "home") as home, patch.object(media, "parked", True),
                                  patch.object(media.apps, "current", "spotify"),
                                  patch.object(media.apps, "process", browser)):
                                self.assertEqual(media.spotify_pid, browser.pid)
                                async with media.lock:
                                    await asyncio.wait_for(self.phone_media("stop"), 1)
                                home.assert_not_awaited()
                                self.assertEqual(media.spotify_pid, browser.pid)
                        elif reason == "photo":
                            self.core.photos.open()
                            self.core.photos.close()
                        else:
                            layer = self.core.overlay("show", {
                                "type": "confirmation" if reason == "dialog" else "system", "text": "Test"
                            })["overlay"]
                            self.core.overlay("dismiss", {"id": layer["id"], "revision": 1})
                        allowed = reason == "notice"
                        self.assertEqual(bool(self.core.films), allowed)
                        self.assertEqual(bool(self.core.assistant.key), allowed)
                        reply = await client.post("/api/v1/assistant/picks",
                            headers={"Authorization": "Bearer " + grant["token"]},
                            json={"cards": [{"title": "Snow Moon", "reason": "A gentle mystery."}]})
                        self.assertEqual(reply.status, 204 if allowed else 401)
                        self.assertEqual(bool(self.core.overlays.current), allowed)
                        with self.assertRaises(web.HTTPConflict):
                            await self.core.handle("assistant.ask", request, True)
                        self.assertEqual((await broker.receive(timeout=2)).type, aiohttp.WSMsgType.CLOSE)

    async def test_film_link(self):
        path = "/api/v1/assistant/link"
        row = {"cards": [{"title": "Snow Moon", "reason": "A gentle mystery."}]}
        with self.assertRaises(ValueError):
            await self.core.handle("assistant.link", {}, True)
        async with await self.tls_client() as client:
            async def issue():
                link = await self.core.handle("assistant.link", {}, True)
                self.assertEqual(set(link), {"link", "origin", "expiresIn"})
                self.assertEqual(link["origin"], self.pair.origin)
                self.assertEqual(link["expiresIn"], 90)
                return {"Authorization": "Bearer " + link["link"]}

            self.pair.issue()
            remote = {"Authorization": "Bearer " + self.pair.redeem(self.pair.code)}
            action = {"action": "assistant.link"}
            self.assertEqual((await client.post("/api/v1/action", headers=remote, json=action)).status, 403)
            self.assertEqual((await client.get(path, headers=remote)).status, 401)
            grant = await self.core.handle("assistant.invite", {}, True)
            display = {"Authorization": "Bearer " + grant["token"]}
            self.assertEqual((await client.get(path, headers=display)).status, 401)
            stale = await issue()
            headers = await issue()
            self.assertEqual((await client.get(path, headers=stale)).status, 401)
            self.assertEqual((await client.get("/api/v1/events", headers=headers)).status, 401)
            self.assertEqual((await client.post("/api/v1/action", headers=headers,
                                               json={"action": "remote.state"})).status, 401)
            self.assertEqual((await client.post("/api/v1/assistant/picks", headers=headers, json=row)).status, 401)
            self.assertEqual((await client.get(path, headers={**headers, "Origin": self.pair.origin})).status, 403)
            self.assertEqual((await client.get(path + "?test=1", headers=headers)).status, 403)
            self.assertEqual((await client.get(path, headers=headers)).status, 400)  # Not an upgrade
            self.core.assistant.deadline = 0
            self.assertEqual((await client.get(path, headers=headers)).status, 401)
            headers = await issue()
            await self.core.handle("assistant.cancel", {}, True)
            self.assertEqual((await client.get(path, headers=headers)).status, 401)
            headers = await issue()
            self.pair.issue()
            self.pair.redeem(self.pair.code)
            self.assertEqual((await client.get(path, headers=headers)).status, 401)
            headers = await issue()
            queue = asyncio.Queue()
            self.core.subscribers[queue] = True

            async def connect():
                try:
                    return await client.ws_connect(path, headers=headers)
                except aiohttp.WSServerHandshakeError as error:
                    self.assertEqual(error.status, 401)
                    return None

            sockets = await asyncio.gather(connect(), connect())
            broker, = [ws for ws in sockets if ws is not None]
            self.addAsyncCleanup(broker.close)
            offer = (await asyncio.wait_for(queue.get(), 2))["filmOffer"]
            await self.core.handle("assistant.ask", {"id": offer, "mood": 0}, True)
            self.assertEqual(await broker.receive_json(timeout=2), {"mood": 0})
            await broker.send_str("invite")
            grant = await broker.receive_json(timeout=2)
            self.assertNotEqual(display["Authorization"], "Bearer " + grant["token"])
            await self.core.handle("remote.revokeOne", {"id": grant["audience"][0]}, True)
            self.assertIsNone(self.core.films)
            self.assertFalse(self.core.assistant.key)
            self.assertEqual((await client.get(path, headers=headers)).status, 401)
            endpoint = "/api/v1/assistant/picks"
            previous = {"Authorization": "Bearer " + grant["token"]}
            self.assertEqual((await client.post(endpoint, headers=previous, json=row)).status, 401)
            # A fresh connection must review the new audience. The old
            # grant cannot consume the replacement; the new grant can
            # still expire during upload.
            async with client.ws_connect(path, headers=await issue()) as replacement:
                async with asyncio.timeout(2):
                    while not (offer := (await queue.get()).get("filmOffer")):
                        pass
                await self.core.handle("assistant.ask", {"id": offer, "mood": 2}, True)
                self.assertEqual(await replacement.receive_json(timeout=2), {"mood": 2})
                await replacement.send_str("invite")
                fresh = await replacement.receive_json(timeout=2)
                self.assertEqual(fresh["audience"], grant["audience"][1:])
                self.assertEqual((await client.post(endpoint, headers=previous, json=row)).status, 401)
                current = {"Authorization": "Bearer " + fresh["token"]}
                read_json = web.Request.json

                async def expire_during_read(request):
                    self.core.assistant.deadline = asyncio.get_running_loop().time()
                    return await read_json(request)

                with patch.object(web.Request, "json", expire_during_read):
                    self.assertEqual((await client.post(endpoint, headers=current, json=row)).status, 401)
                self.assertLessEqual(self.core.assistant.deadline, asyncio.get_running_loop().time())
                self.assertIsNone(self.core.overlays.current)

    async def test_server_address_pipe(self):
        runtime = self.root / "visus"
        runtime.mkdir()
        await web.UnixSite(await self.runner(True), str(runtime / "core.sock")).start()
        client = [sys.executable, "-B", VISUS / "core/client.py"]
        if os.environ.get("VISUS_TEST_PACKAGED_TOOLS") == "1":
            client = ["visusctl"]
        with patch.object(self.core, "handle", new_callable=AsyncMock, return_value={"apps": []}) as handle:
            proc = await asyncio.create_subprocess_exec(*client, "app.server", stdin=-1, stdout=-1,
                stderr=-1, env=dict(os.environ, XDG_RUNTIME_DIR=str(self.root)))
            data = {"url": "https://library.invalid"}
            output, error = await asyncio.wait_for(proc.communicate(json.dumps(data).encode() + b"\n"), 3)
            self.assertEqual(proc.returncode, 0)
            self.assertFalse(data["url"].encode() in output + error)
            self.assertTrue(handle.await_args.args == ("app.server", data, True))

    async def test_handoff_forced_command(self):
        import issue_link

        with (patch.object(sys, "argv", ["issue_link"]) as argv,
              patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": "visus-film-link"}, clear=True),
              patch("issue_link.subprocess.run") as run, patch("issue_link.os.write") as write,
              patch("issue_link.os.fstat", return_value=Mock(st_mode=0o010600)) as fd):
            for command in ("", "sh", "visus-film-link ", "visus-film-link; echo", "assistant.cancel",
                            "visus-film-link\n", "visus-film-link --forward"):
                with patch.dict(os.environ, SSH_ORIGINAL_COMMAND=command):
                    self.assertNotEqual(issue_link.issue(), 0)
            for name in ("SSH_TTY", "SSH_AUTH_SOCK", "DISPLAY"):
                with patch.dict(os.environ, {name: "fixture"}):
                    self.assertNotEqual(issue_link.issue(), 0)
            argv.append("anything")
            self.assertNotEqual(issue_link.issue(), 0)
            argv.pop()
            fd.return_value.st_mode = 0o100600
            self.assertNotEqual(issue_link.issue(), 0)
            run.assert_not_called()
            write.assert_not_called()
            fd.return_value.st_mode = 0o010600
            for status, raw in ((1, b"failure\n"), (0, b"two\nlines\n"), (0, b"x" * 1024 + b"\n")):
                run.return_value = Mock(returncode=status, stdout=raw)
                self.assertNotEqual(issue_link.issue(), 0)
            write.assert_not_called()

    async def test_handoff_exclusive(self):
        from visus_handoff import stand_in
        import handoff

        (self.root / "visus").mkdir()
        await web.UnixSite(await self.runner(True), str(self.root / "visus/core.sock")).start()
        async with await self.tls_client() as client:
            binding = stand_in(self.root, self.pair.origin, "1" * 32, "2" * 32)
            for value in (False, 1, None):
                with self.assertRaises(ValueError):
                    await self.core.handle("assistant.link", {"ifIdle": value}, True)
            with self.assertRaises(web.HTTPForbidden):
                await self.core.handle("assistant.link", {"ifIdle": True}, False)
            for action in ("assistant.invite", "assistant.link"):
                await self.core.handle(action, {}, True)
                before = vars(self.core.assistant).copy()
                with self.assertRaises(ValueError):
                    await handoff._ticket(binding)
                self.assertTrue(before == vars(self.core.assistant))
                self.core.assistant.deadline = 0
            results = await asyncio.gather(handoff._ticket(binding), handoff._ticket(binding), return_exceptions=True)
            self.assertEqual(sum(isinstance(item, ValueError) for item in results), 1)
            (ticket, _), = [item for item in results if isinstance(item, tuple)]
            path = "/api/v1/assistant/link"
            headers = {"Authorization": "Bearer " + ticket["link"]}
            async with client.ws_connect(path, headers=headers) as broker:
                session = self.core.films
                with self.assertRaises(ValueError):
                    await handoff._ticket(binding)
                self.assertIs(self.core.films, session)
                await self.core.handle("assistant.ask", {"id": session.id, "mood": 1}, True)
                await broker.receive_json(timeout=2)
                await broker.send_str("invite")
                grant = await broker.receive_json(timeout=2)
                await self.core.handle("assistant.cancel", {}, True)
                self.assertEqual((await broker.receive(timeout=2)).type, aiohttp.WSMsgType.CLOSE)
                response = await client.post("/api/v1/assistant/picks",
                    headers={"Authorization": "Bearer " + grant["token"]},
                    json={"cards": [{"title": "Snow Moon", "reason": "A gentle mystery."}]})
                self.assertEqual(response.status, 401)
            for end in ("cancel", "expiry"):
                link, _ = await handoff._ticket(binding)
                if end == "cancel":
                    await self.core.handle("assistant.cancel", {}, True)
                else:
                    self.core.assistant.deadline = 0
                response = await client.get(path, headers={"Authorization": "Bearer " + link["link"]})
                self.assertEqual(response.status, 401)
            self.assertIsNone(self.core.overlays.current)

    async def test_handoff_loss(self):
        from dataclasses import replace
        from visus_handoff import stand_in
        import handoff

        (self.root / "visus").mkdir()
        await web.UnixSite(await self.runner(True), str(self.root / "visus/core.sock")).start()
        async with await self.tls_client():
            attempts = self.root / "attempts"
            lost = asyncio.Event()
            binding = stand_in(self.root, self.pair.origin, "1" * 32, "2" * 32)
            channel = Mock()
            channel.current.side_effect = lambda *ids: not lost.is_set() and ids == (
                binding.target_id, binding.pairing_id, binding.origin)
            channel.wait_closed = lost.wait
            channel.exchange = AsyncMock()
            channel.send = AsyncMock()

            async def begin(start):
                return await start.run(channel, now_ms=lambda: 0)

            foreign = replace(binding, target_id="3" * 32)
            self.assertEqual(await begin(handoff.Start(foreign)), "withdrawn")
            with self.assertRaises(FileNotFoundError):
                await begin(handoff.Start(replace(binding, certificate=str(self.root / "missing"))))
            for host in ("https://example.invalid:22", "https://203.0.113.1:22",
                         "https://127.0.0.1:22/extra", "https://user@127.0.0.1:22"):
                with self.assertRaises(ValueError):
                    replace(binding, origin=host).command()
            for field in ("known_hosts", "identity", "ssh"):
                with self.assertRaises(ValueError):
                    replace(binding, **{field: "/tmp/example -R"}).command()
            self.assertFalse(attempts.exists())
            for outcome in ("host-denied", "stall", "lost"):
                binding = stand_in(self.root, self.pair.origin, "1" * 32, "2" * 32, outcome=outcome)
                start = handoff.Start(binding)
                if outcome == "stall":
                    task = asyncio.create_task(begin(start))
                    async with asyncio.timeout(3):
                        while not attempts.exists():
                            await asyncio.sleep(.01)
                    lost.set()
                    self.assertEqual(await asyncio.wait_for(task, 2), "withdrawn")
                    lost.clear()
                else:
                    with self.assertRaises(ValueError if outcome == "host-denied" else ConnectionError):
                        await begin(start)
                with self.assertRaises(RuntimeError):
                    await begin(start)
                self.assertEqual(attempts.read_text(), "start\n")
                attempts.unlink()
                self.assertIsNone(self.core.films)
                self.assertEqual(bool(self.core.assistant.key), outcome == "lost")
            # Ambiguous transport loss: no global cleanup that could cancel
            # someone else's ticket. Only local revocation or expiry frees it.
            await self.core.handle("assistant.cancel", {}, True)
            self.assertFalse(self.core.assistant.key)
            # A matching transport pin cannot substitute for TV TLS trust.
            binding = stand_in(self.root, self.pair.origin, "1" * 32, "2" * 32)
            self.allow_failed_handshake()
            with patch.object(actuarius, "tv_trust", return_value=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)):
                with self.assertRaises(ConnectionError):
                    await begin(handoff.Start(binding))
            self.assertIsNone(self.core.films)
            self.assertEqual(attempts.read_text(), "start\n")
            await self.core.handle("assistant.cancel", {}, True)
            channel.exchange.assert_not_awaited()
            channel.send.assert_not_awaited()

    async def test_private_film_pipe(self):
        runtime = self.root / "visus"
        runtime.mkdir()
        await web.UnixSite(await self.runner(True), str(runtime / "core.sock")).start()
        client = [sys.executable, "-B", VISUS / "core/client.py", "assistant.link"]
        check = [sys.executable, "-B", VISUS / "companion/check_link.py"]
        if os.environ.get("VISUS_TEST_PACKAGED_TOOLS") == "1":
            client = ["visusctl", "assistant.link"]
            check = ["visus-check-link"]
        env = dict(os.environ, XDG_RUNTIME_DIR=str(self.root))
        async with await self.tls_client():
            with (self.root / "not-a-pipe").open("wb") as file:
                proc = await asyncio.create_subprocess_exec(*client, stdout=file, stderr=-1, env=env)
                await proc.communicate()
                self.assertNotEqual(proc.returncode, 0)
                self.assertEqual(file.tell(), 0)
                self.assertFalse(self.core.assistant.key)
            queue = asyncio.Queue()
            self.core.subscribers[queue] = True
            # A stale but well-formed ticket must never tell the owner to
            # select a mood. Replaying a cancelled link cannot reopen the TV.
            stale = await self.core.handle("assistant.link", {}, True)
            await self.core.handle("assistant.cancel", {}, True)
            async def reject(raw):
                rejected = await asyncio.create_subprocess_exec(*check, self.pair.origin, self.root / "cert",
                    stdin=-1, stdout=-1, stderr=-1, env=env)
                try:
                    output, error = await asyncio.wait_for(rejected.communicate(raw), 4)
                finally:
                    if rejected.returncode is None:
                        rejected.kill()
                        await rejected.wait()
                self.assertNotEqual(rejected.returncode, 0)
                self.assertFalse(output, "TV directions appeared without a connected offer")
                self.assertTrue(all(ticket["link"].encode() not in error for ticket in (stale, fresh)))
                self.assertIsNone(self.core.films)

            fresh = await self.core.handle("assistant.link", {}, True)
            line = json.dumps(fresh).encode() + b"\n"
            for raw in (json.dumps(stale).encode() + b"\n", b'{"error":"unavailable"}\n',
                        line * 2, line.rstrip(), b" " * 1024 + line,
                        b'{"expiresIn":90,' + line[1:]):
                await reject(raw)
                self.assertTrue(self.core.assistant.key)
                self.assertTrue(queue.empty())
            await self.core.handle("assistant.cancel", {}, True)
            read, write = os.pipe()
            try:
                sender = await asyncio.create_subprocess_exec(*client, stdout=write, stderr=-1, env=env)
                receiver = await asyncio.create_subprocess_exec(*check, self.pair.origin, self.root / "cert",
                    stdin=read, stdout=-1, stderr=-1, env=env)
            finally:
                os.close(write)
                os.close(read)
            try:
                self.assertEqual(await asyncio.wait_for(sender.wait(), 3), 0)
                offer = await asyncio.wait_for(queue.get(), 4)
                self.assertIn(b"Connection check only", await asyncio.wait_for(receiver.stdout.readline(), 2))
                self.assertIn(b"Ask Actuarius", await asyncio.wait_for(receiver.stdout.readline(), 2))
                await self.core.handle("assistant.ask", {"id": offer["filmOffer"], "mood": 3}, True)
                output, error = await asyncio.wait_for(receiver.communicate(), 4)
                self.assertEqual(receiver.returncode, 0, error)
                self.assertIn(b"Connection verified", output)
                self.assertNotIn(b"Take me away", output + error)
                self.assertFalse(self.core.assistant.key or self.core.films or self.core.overlays.current)
            finally:
                for proc in (sender, receiver):
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()

    def allow_failed_handshake(self):
        # A refused TV certificate also resets the test server transport.
        loop = asyncio.get_running_loop()
        previous = loop.get_exception_handler()

        def handshake_error(loop, context):
            if (context.get("message") == "Error on transport creation for incoming connection"
                    and isinstance(context.get("exception"), ConnectionResetError)):
                return
            if previous:
                previous(loop, context)
            else:
                loop.default_exception_handler(context)

        loop.set_exception_handler(handshake_error)
        self.addCleanup(loop.set_exception_handler, previous)

    async def test_film_link_trust(self):
        async with await self.tls_client():
            cert = self.root / "cert"
            tls = ssl.create_default_context(cafile=str(cert))
            link = await self.core.handle("assistant.link", {}, True)
            callback = AsyncMock()

            async def attempt(origin, trust, ticket=link):
                return await actuarius.listen_once(link=ticket, origin=origin, tls=trust,
                    authorize=callback, turn=callback, review=callback)

            public = "https://203.0.113.1:8789"
            with self.assertRaises(ValueError):
                actuarius.link_headers({**link, "origin": public}, public)
            for origin in ("http://127.0.0.1:8789", "https://127.0.0.1:1"):
                with self.assertRaises(ValueError):
                    await attempt(origin, tls)
            with self.assertRaises(ValueError):
                await attempt(self.pair.origin, False)
            with self.assertRaises(ValueError):
                await attempt(self.pair.origin, ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
                              {**link, "link": "invalid"})
            self.allow_failed_handshake()
            with self.assertRaises(ConnectionError):
                await attempt(self.pair.origin, ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
            self.assertTrue(self.core.assistant.key)
            self.assertIsNone(self.core.films)

            paths = []

            async def redirect(request):
                paths.append(request.path)
                raise web.HTTPFound("/elsewhere")

            app = web.Application()
            app.router.add_get("/{path:.*}", redirect)
            runner = web.AppRunner(app, access_log=None)
            await runner.setup()
            self.addAsyncCleanup(runner.cleanup)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, self.root / "key")
            await web.TCPSite(runner, "127.0.0.1", 0, ssl_context=context).start()
            origin = "https://127.0.0.1:" + str(runner.addresses[0][1])
            with self.assertRaisesRegex(ValueError, "redirects"):
                await attempt(origin, tls, {"origin": origin, "expiresIn": 90, "link": "X" * 43})
            self.assertEqual(paths, ["/api/v1/assistant/link"])
            callback.assert_not_awaited()

    async def test_film_channel_closure(self):
        import films

        binding = dict(target_id="1" * 32, pairing_id="2" * 32, origin="fixture")

        @asynccontextmanager
        async def invitation():
            yield dict(origin="fixture", expiresIn=90, audience=[])

        async def broker(socket, link, origin, tls, request):
            return await request(1, invitation, lambda: True)

        async def trial(stage, order, error, reply=None):
            closed = asyncio.Event()
            channel = Mock()
            channel.current.side_effect = lambda *args: not closed.is_set()
            channel.closed_reply.return_value = None
            channel.send = AsyncMock()

            async def wait_closed():
                await closed.wait()
                if order == "exchange":
                    await asyncio.Future()
                if error is not None:
                    raise error

            async def exchange(raw):
                message = json.loads(raw)
                if stage == "show" and message["type"] == "film.request":
                    del message["mood"]
                    if reply == "between":
                        closed.set()
                    return json.dumps(dict(message, type="film.ready")).encode()
                if reply == "between":
                    self.fail("Advanced past EOF after ready")
                if reply:
                    message.pop("mood", None)
                    message.pop("browsers", None)
                    message.pop("audience_id", None)
                    message["type"] = "film.cancel"
                    if reply == "wrong":
                        message["target_id"] = "0" * 32
                    if reply == "valid":
                        message["type"] = "film.ready"
                        if stage == "show":
                            message.update(type="film.release", delivery_id="a" * 16,
                                           audience_id=json.loads(raw)["audience_id"], expires_at_ms=9000,
                                           cards=[dict(title="Snow Moon", reason="A comedy.")])
                    channel.closed_reply.return_value = b"{" if reply == "bad" else json.dumps(message).encode()
                closed.set()
                if order == "closed":
                    await asyncio.Future()
                if order == "both":
                    await asyncio.sleep(0)
                if reply:
                    return channel.closed_reply()
                raise error or EOFError()

            channel.wait_closed = wait_closed
            channel.exchange = exchange
            async with asyncio.timeout(2):
                return await films.run_once(channel, link=None, tls=None, now_ms=lambda: 0, **binding)

        with patch.object(actuarius, "_broker", broker), patch.object(actuarius, "_post_cards") as post:
            for stage in ("ask", "show"):
                for order in ("exchange", "closed", "both"):
                    with self.subTest(stage=stage, order=order):
                        self.assertEqual(await trial(stage, order, None), "withdrawn")
                        self.assertEqual(await trial(stage, order, None, "cancel"), "declined")
                        self.assertEqual(await trial(stage, order, None, "valid"), "withdrawn")
                        if stage == "show":
                            self.assertEqual(await trial(stage, order, None, "between"), "withdrawn")
                        for reply in ("bad", "wrong"):
                            with self.assertRaises(ValueError):
                                await trial(stage, order, None, reply)
                        for error in (ValueError(), OSError(), TimeoutError(), asyncio.IncompleteReadError(b"x", 4)):
                            with self.assertRaises(type(error)) as caught:
                                await trial(stage, order, error)
                            self.assertIs(caught.exception, error)
            post.assert_not_awaited()

    async def test_film_adapter(self):
        import films

        examples = json.loads((VISUS / "companion/films.example.json").read_text())
        request, ready, audience, release, receipt, cancel = examples
        binding = dict(target_id=request["target_id"], pairing_id=request["pairing_id"])
        queue = asyncio.Queue()
        self.core.subscribers[queue] = True
        async with await self.tls_client():
            tls = ssl.create_default_context(cafile=str(self.root / "cert"))
            self.pair.issue()
            self.pair.redeem(self.pair.code)
            labels = [d["id"] for d in (await self.pair.local("status"))["devices"]]
            audience["browsers"] = labels
            seen = set()
            for case in ("unenrolled", "deny", "cancel", "foreign", "expired", "late", "stale", "action",
                         "withdraw", "logout", "revoked", "accepted"):
                with self.subTest(case=case):
                    closed = asyncio.Event()
                    waiting = asyncio.Event()
                    channel = Mock()
                    channel.wait_closed = closed.wait
                    channel.current.return_value = case != "unenrolled"
                    channel.closed_reply.return_value = None
                    channel.send = AsyncMock()
                    if case == "accepted":
                        channel.send.side_effect = ConnectionError("Lost receipt")
                    now = 1900000000000
                    clock = Mock(side_effect=[now, now + (10000 if case == "late" else 1)])
                    messages = []

                    async def exchange(raw):
                        data = json.loads(raw)
                        messages.append(data)
                        if len(messages) == 1:
                            rid = data["request_id"]
                            self.assertNotIn(rid, seen)
                            seen.add(rid)
                            self.assertEqual(data, {**request, "request_id": rid})
                            self.assertFalse(self.core.assistant.key)
                            response = cancel if case == "deny" else ready
                        else:
                            rid = messages[0]["request_id"]
                            aid = data["audience_id"]
                            self.assertEqual(data, {**audience, "request_id": rid, "audience_id": aid})
                            self.assertTrue(self.core.assistant.key)
                            if case in ("withdraw", "logout"):
                                waiting.set()
                                await asyncio.Future()
                            response = {**release, "audience_id": aid}
                            if case == "foreign":
                                response["pairing_id"] = "0" * 32
                            if case == "stale":
                                response["audience_id"] = "0" * 32
                            if case == "action":
                                response["cards"] = [{**release["cards"][0], "launch": "browser"}]
                            if case == "expired":
                                response["expires_at_ms"] = now
                            if case == "cancel":
                                response = cancel
                            if case == "revoked":
                                channel.current.return_value = False
                        return json.dumps({**response, "request_id": rid}).encode()

                    channel.exchange = exchange
                    link = await self.core.handle("assistant.link", {}, True)
                    task = asyncio.create_task(films.run_once(channel, link=link, origin=self.pair.origin,
                                                              tls=tls, now_ms=clock, **binding))
                    if case == "unenrolled":
                        self.assertEqual(await asyncio.wait_for(task, 2), "withdrawn")
                        self.assertTrue(queue.empty())
                        self.assertFalse(messages)
                        continue
                    offer = (await asyncio.wait_for(queue.get(), 2))["filmOffer"]
                    await self.core.handle("assistant.ask", {"id": offer, "mood": 1}, True)
                    if case in ("withdraw", "logout"):
                        await asyncio.wait_for(waiting.wait(), 2)
                        if case == "withdraw":
                            await self.core.handle("assistant.withdraw", {"id": offer}, True)
                        else:
                            closed.set()
                    if case in ("foreign", "expired", "stale", "action"):
                        with self.assertRaises(ValueError):
                            await asyncio.wait_for(task, 2)
                    else:
                        expected = {"deny": "declined", "cancel": "declined", "late": "refused",
                                    "revoked": "refused", "accepted": "accepted"}
                        self.assertEqual(await asyncio.wait_for(task, 2), expected.get(case, "withdrawn"))
                    self.assertFalse((await asyncio.wait_for(queue.get(), 2))["filmOffer"])
                    self.assertFalse(self.core.assistant.key or self.core.films)
                    self.assertEqual(bool(self.core.overlays.current), case == "accepted")
                    if case in ("late", "accepted"):
                        channel.send.assert_awaited_once()
                        self.assertEqual(json.loads(channel.send.call_args.args[0]), {
                            **receipt, "request_id": messages[0]["request_id"],
                            "audience_id": messages[1]["audience_id"], "status": expected[case]})
                    elif case in ("withdraw", "foreign", "expired", "stale", "action"):
                        channel.send.assert_awaited_once()
                        self.assertEqual(json.loads(channel.send.call_args.args[0]),
                                         {**cancel, "request_id": messages[0]["request_id"]})
                    else:
                        channel.send.assert_not_awaited()

    async def test_film_examples(self):
        import films

        # Check the proposed handoff against the real, narrower TV API.
        # This is not a Relay implementation or an approval simulator.
        path = VISUS / "companion/films.example.json"
        frames = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=actuarius.unique)
        request, ready, audience, release, receipt, cancel = frames
        base = {k: v for k, v in ready.items() if k != "type"}
        valid = json.dumps(ready).encode()
        for raw in (b"\xff", b" " * 16384 + valid, b'{"type":"film.ready",' + valid[1:],
                    json.dumps(request).encode(), json.dumps({**ready, "v": "other"}).encode(),
                    json.dumps({**ready, "request_id": "stale"}).encode()):
            with self.assertRaises(ValueError):
                films.frame(raw, base, "film.ready", set())
        self.assertEqual([frame["type"] for frame in frames], [
            "film.request", "film.ready", "film.audience", "film.release", "film.receipt", "film.cancel"])
        self.assertEqual(actuarius.MOODS[request["mood"]], "Unwind")
        for frame in frames:
            self.assertEqual(frame["v"], "atrium.films.draft1")
            for key in ("request_id", "target_id", "pairing_id"):
                self.assertEqual(frame[key], request[key])
        self.assertEqual(actuarius.browser_labels(audience["browsers"]), tuple(audience["browsers"]))
        labels = [f"0000-0000-{i:04X}" for i in range(33)]
        self.assertEqual(len(actuarius.browser_labels(labels[:32])), 32)
        for bad in (labels, labels[:2][::-1], labels[:1] * 2, ["abcd-1234-0000"], [1], "0000-0000-0000"):
            with self.assertRaises(ValueError):
                actuarius.browser_labels(bad)
        self.assertEqual(audience["audience_id"], release["audience_id"])
        self.assertEqual(receipt["audience_id"], release["audience_id"])
        self.assertEqual(receipt["delivery_id"], release["delivery_id"])
        self.assertEqual(receipt["status"], "accepted")
        row = {"cards": release["cards"]}
        expected = actuarius.suggestions(json.dumps(row))
        with self.assertRaises(ValueError):
            actuarius.suggestions(json.dumps(release))

        async with await self.tls_client() as client:
            grant = await self.core.handle("assistant.invite", {}, True)
            headers = {"Authorization": "Bearer " + grant["token"]}

            async def submit(body):
                async with client.post("/api/v1/assistant/picks", headers=headers, json=body) as reply:
                    return reply.status

            self.assertEqual(await submit(release), 400)
            self.assertIsNone(self.core.overlays.current)
            self.assertEqual(await submit(row), 204)
            visible = self.core.overlays.current
            self.assertEqual(tuple((c["text"], c["reason"]) for c in visible["components"]), expected)
            for key in ("request_id", "target_id", "pairing_id", "audience_id", "delivery_id"):
                self.assertNotIn(release[key], json.dumps(visible))
            self.assertEqual(await submit(row), 401)

    async def test_film_request(self):
        sock = str(self.root / "core.sock")
        await web.UnixSite(await self.runner(True), sock).start()
        queue = asyncio.Queue()
        self.core.subscribers[queue] = True
        async with await self.tls_client():
            tls = ssl.create_default_context(cafile=str(self.root / "cert"))
            turn = AsyncMock()
            review = AsyncMock()

            async def begin(authorize):
                task = asyncio.create_task(actuarius.listen_once(sock, authorize=authorize, turn=turn,
                    origin=self.pair.origin, tls=tls, review=review))
                event = await asyncio.wait_for(queue.get(), 2)
                identifier = event["filmOffer"]
                self.assertTrue(identifier)
                await self.core.handle("assistant.ask", {"id": identifier, "mood": 2}, True)
                return task, identifier

            authorize = AsyncMock(return_value=None)
            task, _ = await begin(authorize)
            self.assertEqual(await asyncio.wait_for(task, 2), "declined")
            authorize.assert_awaited_once_with("Keep me guessing")
            turn.assert_not_awaited()
            self.assertFalse((await asyncio.wait_for(queue.get(), 2))["filmOffer"])

            async def reply(body):
                self.assertIn("Keep me guessing", body["message"])
                self.assertIn("No horror", body["message"])
                text = '{"cards":[{"title":"Snow Moon","reason":"A gentle mystery."}]}'
                return "settled", dict(body, state="succeeded", reply=text,
                                       replies=[dict(bot_id="a", name="Actuarius", text=text)])

            opened = asyncio.Event()
            closed = asyncio.Event()

            async def pending(_):
                opened.set()
                try:
                    await asyncio.Future()
                finally:
                    closed.set()

            authorize.return_value = "No horror"
            turn.side_effect = reply
            review.side_effect = pending
            task, identifier = await begin(authorize)
            await asyncio.wait_for(opened.wait(), 2)
            await self.core.handle("assistant.withdraw", {"id": identifier}, True)
            self.assertEqual(await asyncio.wait_for(task, 2), "withdrawn")
            self.assertTrue(closed.is_set())
            self.assertFalse(self.core.assistant.key)
            self.assertFalse((await asyncio.wait_for(queue.get(), 2))["filmOffer"])
            self.assertIsNone(self.core.overlays.current)

            review.side_effect = None
            review.return_value = True
            task, _ = await begin(authorize)
            self.assertEqual(await asyncio.wait_for(task, 2), "accepted")
            self.assertEqual(self.core.overlays.current["components"][0]["text"], "Snow Moon")
            self.assertIsNone(self.core.films)
            self.assertFalse(self.core.assistant.key)

    async def test_unix_owner(self):
        sock = str(self.root / "core.sock")
        await web.UnixSite(await self.runner(True), sock).start()
        async with aiohttp.ClientSession(connector=aiohttp.UnixConnector(path=sock)) as client:
            async def check():
                return await client.post("http://localhost/api/v1/action", json={"action": "remote.status"})
            self.assertEqual((await check()).status, 200)
            with patch("transport.os.getuid", return_value=os.getuid() + 1):
                self.assertEqual((await check()).status, 403)

    async def tls_client(self):
        cert, key = str(self.root / "cert"), str(self.root / "key")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-days", "1", "-keyout", key, "-out", cert], check=True, stderr=subprocess.PIPE)
        cfg = self.root / "remote.json"
        cfg.write_text(json.dumps(dict(address=str(ipaddress.ip_network("10.0.0.0/8")[1]), hostname="localhost", cert=cert, key=key)))
        _, _, context = tls_config(cfg)
        runner = await self.runner(False)
        await web.TCPSite(runner, "127.0.0.1", 0, ssl_context=context).start()
        origin = self.pair.origin = "https://127.0.0.1:" + str(runner.addresses[0][1])
        connector = aiohttp.TCPConnector(ssl=ssl.create_default_context(cafile=cert))
        return aiohttp.ClientSession(origin, connector=connector)

    @unittest.skipUnless(shutil.which("openssl"), "Requires openssl")
    async def test_tls_pair_events_revoke(self):
        async with await self.tls_client() as client:
            self.assertIn("Visus", await (await client.get("/")).text())
            self.assertEqual((await client.get("/test.cjs")).status, 404)
            endpoint = "/api/v1/action"
            self.assertEqual((await client.post(endpoint)).status, 401)
            forged = {"action": "remote.pair", "data": {"approved": True, "local": True}}
            self.assertEqual((await client.post(endpoint, json=forged)).status, 401)
            fake_save = {"action": "ha.configure", "data": {"approved": True, "purpose": "ha-save"}}
            self.assertEqual((await client.post(endpoint, json=fake_save)).status, 401)
            async def redeem(code):
                return await client.post("/api/v1/pair", json={"code": code})
            self.pair.issue()
            self.pair.expiry = 0
            self.assertEqual((await redeem(self.pair.code)).status, 401)
            code = self.pair.issue().split("#pair=")[1]
            token = (await (await redeem(code)).json())["token"]
            self.assertNotIn(token, self.pair.path.read_text())
            self.assertEqual((await redeem(code)).status, 401)
            client.headers["Authorization"] = "Bearer " + token
            self.assertEqual((await client.post(endpoint, json=forged)).status, 403)
            self.assertEqual((await client.post(endpoint, json=fake_save)).status, 403)
            self.assertFalse(self.pair.code)
            for name in ("ha.configure", "app.reset", "app.server", "remote.pair", "power.cancel", "overlay.event"):
                self.assertEqual((await client.post(endpoint, json={"action": name})).status, 403)
            self.assertEqual((await client.post(endpoint, headers={"Origin": "https://other.test"})).status, 403)
            async with client.ws_connect("/api/v1/events") as ws:
                self.core.emit("private", private=True)
                reply = await client.post(endpoint, json={"action": "notification.show", "data": {"text": "Test"}})
                self.assertEqual(reply.status, 200)
                self.assertEqual((await ws.receive_json(timeout=2))["event"], "overlay")
                await self.pair.local("revoke")
                self.core.emit("revoked")
                self.assertEqual((await ws.receive(timeout=2)).type, aiohttp.WSMsgType.CLOSE)
            self.assertEqual((await client.post(endpoint)).status, 401)

    async def test_setup_fields_stay_local(self):
        private = ("https://library.invalid", "https://rooms.invalid", "synthetic-field")
        status = {"server": private[0], "apps": [], "active": ""}
        self.core.ha.url, self.core.ha.token = private[1:]
        async with await self.tls_client() as phone:
            self.pair.issue()
            phone.headers["Authorization"] = "Bearer " + self.pair.redeem(self.pair.code)

            async def check(name, data=None):
                reply = await phone.post("/api/v1/action", json={"action": name, "data": data or {}})
                self.assertEqual(reply.status, 200)
                result = await reply.json()
                self.assertFalse(any(value in json.dumps(result) for value in private), name)
                return result

            with patch.object(self.core.media.apps, "_status", return_value=status), \
                    patch.object(self.core.media, "home", new_callable=AsyncMock):
                self.assertIn("apps", await check("app.status"))
                for name, data in (("app.home", {}), ("input.key", {"key": "Home"})):
                    self.assertIn("active", await check(name, data))
                self.assertEqual((await self.core.handle("app.status", {}, True))["server"], private[0])
            self.assertIn("entities", await check("ha.status"))
            state = await self.core.handle("ha.status", {}, True)
            self.assertEqual(state["url"], private[1])
            self.assertNotIn("token", state)
            async with phone.ws_connect("/api/v1/events") as ws:
                self.core.emit("ha", state=state)
                message = await ws.receive_json(timeout=2)
                self.assertIn("entities", message["state"])
                self.assertFalse(any(value in json.dumps(message) for value in private))
                self.assertEqual(state["url"], private[1])

    @patch("server.run", new_callable=AsyncMock, return_value="Volume: 0.25")
    async def test_revoke_only_selected_pairing(self, _run):
        from transport import Pairing, digest
        runner = await self.runner(False)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        host = "127.0.0.1:" + str(runner.addresses[0][1])
        self.pair.origin = "https://" + host

        def pair():
            self.pair.issue()
            return self.pair.redeem(self.pair.code)

        first, second = pair(), pair()
        status = await self.core.handle("remote.status", {}, True)
        devices = status["devices"]
        self.assertEqual(len(devices), 2)
        a, b = [item["id"] for item in devices]
        self.assertNotEqual(a, b)
        for token in (first, second):
            self.assertNotIn(token, json.dumps(status))
            self.assertNotIn(digest(token), json.dumps(status))
        async with aiohttp.ClientSession("http://" + host) as client:
            async def post(token, name="remote.state", **data):
                return await client.post("/api/v1/action", headers={"Authorization": "Bearer " + token},
                                         json={"action": name, "data": data})
            state = await (await post(first)).json()
            self.assertEqual(state["deviceId"], a)
            self.assertNotIn(b, json.dumps(state))
            self.assertEqual((await post(first, "remote.revokeOne", id=b)).status, 403)
            self.assertEqual((await post(first, "remote.revokeOne", id=a)).status, 403)
            self.assertEqual((await post(first, "remote.status")).status, 403)
            await self.core.handle("photo.open", {}, True)
            self.core.photos.offer(digest(second), "fixture", {"width": 1, "height": 1})
            self.addCleanup(self.core.photos.close)
            with self.assertRaises(ValueError):
                await self.core.handle("remote.revoke", {"id": a}, True)
            with patch("transport.device_id", return_value=a), self.assertRaises(ValueError):
                await self.core.handle("remote.revokeOne", {"id": a}, True)
            for bad in ({}, {"id": "unknown"}, {"id": a, "all": True}):
                with self.assertRaises(ValueError):
                    await self.core.handle("remote.revokeOne", bad, True)
            with patch("transport.save", side_effect=OSError):
                with self.assertRaises(OSError):
                    await self.core.handle("remote.revokeOne", {"id": a}, True)
            self.assertEqual(len(self.pair.devices), 2)
            self.pair.issue()
            async with client.ws_connect("/api/v1/events", headers={"Authorization": "Bearer " + first}) as ws:
                reply = await self.core.handle("remote.revokeOne", {"id": a}, True)
                self.assertEqual(reply["devices"], [devices[1]])
                self.assertFalse(self.pair.code)
                self.assertEqual((await ws.receive(timeout=2)).type, aiohttp.WSMsgType.CLOSE)
            self.assertEqual(self.core.photos.phase, "offered")
            self.assertEqual((await post(first)).status, 401)
            self.assertEqual((await (await post(second)).json())["deviceId"], b)
            reloaded = Pairing(self.pair.path)
            self.assertEqual((await reloaded.local("status"))["devices"], [devices[1]])
            with self.assertRaises(ValueError):
                await self.core.handle("remote.revokeOne", {"id": a}, True)
            await self.core.handle("remote.revokeOne", {"id": b}, True)
            self.assertIsNone(self.core.photos.snapshot())
            self.assertEqual((await post(second)).status, 401)

    async def test_video_approval_and_interruption(self):
        runner = await self.runner(False)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        host = "127.0.0.1:" + str(runner.addresses[0][1])
        self.pair.origin = "https://" + host
        self.addCleanup(self.core.photos.close)
        for action in ("video.open", "video.approve", "photo.approve"):
            with self.assertRaises(web.HTTPForbidden):
                await self.core.handle(action, {}, False)
        async with aiohttp.ClientSession("http://" + host) as client:
            base = "/api/v1/video/"
            async def offer(**data):
                return await client.post(base + "offer", json=data)
            self.assertEqual((await offer(bytes=64)).status, 401)
            self.pair.issue()
            client.headers["Authorization"] = "Bearer " + self.pair.redeem(self.pair.code)
            self.assertEqual((await offer(bytes=64)).status, 409)
            await self.core.handle("video.open", {}, True)
            for data in ({"bytes": 2**31 + 1}, {"bytes": True}, {"bytes": 0},
                         {"bytes": 64, "url": "https://example.invalid"}):
                self.assertEqual((await offer(**data)).status, 400)
            self.assertEqual((await client.post("/api/v1/photo/offer", json={"width": 1, "height": 1})).status, 409)
            identifier = (await (await offer(bytes=64)).json())["id"]
            async def chunk(block, offset=0):
                return await client.post(base + "chunk", data=block, headers={
                    "X-Visus-Video": identifier, "X-Visus-Offset": str(offset)})
            self.assertEqual((await chunk(bytes(64))).status, 409)
            await self.core.handle("photo.approve", {"id": identifier}, True)
            self.assertEqual((await chunk(bytes(64), 1)).status, 409)
            self.assertEqual((await chunk(bytes(65))).status, 400)
            with patch("video.player_command") as command:
                self.assertEqual((await chunk(bytes(64))).status, 400)
                command.assert_not_called()
            self.assertFalse(self.core.photos.phase)
            for end in ("cancel", "timeout", "home", "revoke"):
                await self.core.handle("video.open", {}, True)
                identifier = (await (await offer(bytes=64)).json())["id"]
                await self.core.handle("photo.approve", {"id": identifier}, True)
                pipe = self.core.photos.pipe
                with patch.object(pipe, "write", new_callable=AsyncMock) as write:
                    result = await chunk(bytes(64))
                    self.assertEqual((await result.json())["offset"], 64)
                    write.assert_awaited_once_with(bytes(64), 64, True)
                if end == "cancel":
                    self.assertEqual((await client.post(base + "cancel", json={"id": identifier})).status, 200)
                elif end == "timeout":
                    self.core.photos.deadline = 0
                    self.core.photos.expire()
                elif end == "home":
                    await self.core.handle("app.home", {}, False)
                else:
                    await self.core.handle("remote.revoke", {}, True)
                self.assertTrue(pipe.closed)
                self.assertIsNone(self.core.photos.snapshot())
                self.assertEqual((await chunk(bytes(64))).status, 401 if end == "revoke" else 410)

    async def test_screen_repeat_requires_complete_live_frame(self):
        from photos import SCREEN_BYTES
        receiver = self.core.photos
        self.addCleanup(receiver.close)
        receiver.open(screen=True)
        offer = receiver.offer("pc", "test", {"format": "rgb24-deflate-960x540"})
        self.assertTrue(offer["repeatFrame"])
        identifier = offer["id"]
        repeat = b"\x00"
        with self.assertRaises(web.HTTPConflict):
            receiver.append("pc", identifier, 0, repeat)
        receiver.approve(identifier)
        with self.assertRaises(web.HTTPConflict):
            receiver.append("pc", identifier, 0, repeat)
        picture = zlib.compress(bytes(SCREEN_BYTES))
        receiver.append("pc", identifier, 0, picture)
        first = receiver.file
        offset = len(picture)
        deadline = receiver.deadline
        with self.assertRaises(web.HTTPTooManyRequests):
            receiver.append("pc", identifier, offset, repeat)
        receiver.next_frame = 0
        with self.assertRaises(web.HTTPGone):
            receiver.append("other", identifier, offset, repeat)
        with self.assertRaises(web.HTTPConflict):
            receiver.append("pc", identifier, offset - 1, repeat)
        self.assertEqual(receiver.deadline, deadline)
        receiver.end = deadline - 1
        result = receiver.append("pc", identifier, offset, repeat)
        self.assertEqual(result, {"phase": "live", "offset": offset + 1})
        self.assertIs(receiver.file, first)
        self.assertEqual(receiver.deadline, receiver.end)
        receiver.next_frame = 0
        with self.assertRaises(web.HTTPConflict):
            receiver.append("pc", identifier, offset, repeat)
        # A single zero inside a compressed stream is data, not a repeat.
        index = picture.index(repeat, 2)
        receiver.append("pc", identifier, offset + 1, picture[:index])
        partial = receiver.deadline
        receiver.append("pc", identifier, offset + 1 + index, repeat)
        self.assertEqual(receiver.deadline, partial)
        receiver.append("pc", identifier, offset + 2 + index, picture[index + 1:])
        self.assertTrue(first.closed)
        receiver.deadline = 0
        with self.assertRaises(web.HTTPGone):
            receiver.append("pc", identifier, receiver.offset, repeat)
        self.assertIsNone(receiver.file)

    async def test_screen_expiry_during_frame(self):
        from photos import SCREEN_BYTES
        receiver = self.core.photos
        self.addCleanup(receiver.close)
        picture = zlib.compress(bytes(SCREEN_BYTES))
        with patch("photos.time") as clock:
            for boundary in ("stall", "session"):
                clock.monotonic.return_value = 100
                receiver.open(screen=True)
                job = receiver.offer("pc", "test", {"format": "rgb24-deflate-960x540"})["id"]
                receiver.approve(job)
                receiver.append("pc", job, 0, picture)
                previous = receiver.file
                clock.monotonic.return_value = 101 if boundary == "stall" else receiver.end - 1
                if boundary == "session":
                    receiver.deadline = receiver.end
                create = tempfile.NamedTemporaryFile

                def slow_file(**kwargs):
                    output = create(**kwargs)
                    flush = output.flush

                    def delayed():
                        flush()
                        clock.monotonic.return_value = receiver.deadline

                    output.flush = delayed
                    return output

                with patch("photos.tempfile.NamedTemporaryFile", slow_file), \
                        patch.object(receiver, "emit") as events:
                    with self.assertRaises(web.HTTPGone):
                        receiver.append("pc", job, len(picture), picture)
                    events.assert_called_once_with("photo", private=True, photo=None)
                self.assertTrue(previous.closed)
                self.assertIsNone(receiver.file)
                self.assertFalse(list(receiver.runtime.glob("visus-photo-*")))

    async def test_screen_receiver(self):
        from photos import CHUNK, SCREEN_BYTES
        self.pair.origin = "https://visus.test"
        self.pair.devices["pc"] = "test"
        receiver = self.core.photos
        self.addCleanup(receiver.close)
        for action in ("open", "approve", "close"):
            with self.assertRaises(web.HTTPForbidden):
                await self.core.handle("screen." + action, {}, False)
        frame = os.urandom(SCREEN_BYTES)
        blocks = zlib.compress(frame)
        for end in ("cancel", "timeout", "revoke", "invalid", "oversize", "trailing", "short"):
            self.pair.devices["pc"] = "test"
            await self.core.handle("screen.open", {}, True)
            with self.assertRaises(ValueError):
                receiver.offer("pc", "test", {"width": 960, "height": 540})
            offer = receiver.offer("pc", "test", {"format": "rgb24-deflate-960x540"})
            identifier = offer["id"]
            with self.assertRaises(web.HTTPConflict):
                receiver.append("pc", identifier, 0, blocks[:CHUNK])
            receiver.approve(identifier)
            with self.assertRaises(web.HTTPGone):
                receiver.append("other", identifier, 0, blocks[:CHUNK])
            with self.assertRaises(web.HTTPConflict):
                receiver.append("pc", identifier, 1, blocks[:CHUNK])
            with self.assertRaises(ValueError):
                receiver.append("pc", identifier, 0, blocks[:CHUNK+1])
            if end in ("invalid", "oversize", "trailing", "short"):
                bad = {"invalid": b"not zlib", "oversize": zlib.compress(bytes(SCREEN_BYTES + 1)),
                       "trailing": zlib.compress(bytes(SCREEN_BYTES)) + b"x",
                       "short": zlib.compress(b"x")}[end]
                with self.assertRaises(ValueError):
                    receiver.append("pc", identifier, 0, bad)
            else:
                for pos in range(0, len(blocks), CHUNK):
                    assert not receiver.file
                    receiver.append("pc", identifier, pos, blocks[pos:pos + CHUNK])
                path = Path(receiver.file.name)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(path.read_bytes(), b"P6\n960 540\n255\n" + frame)
                self.assertEqual(receiver.phase, "live")
                if end == "timeout":
                    receiver.deadline = 0
                    receiver.expire()
                elif end == "cancel":
                    await self.core.handle("photo.close", {"id": identifier}, True)
                else:
                    await self.core.handle("remote.revoke", {}, True)
                self.assertFalse(path.exists())
            self.assertIsNone(receiver.snapshot())
            self.assertIsNone(receiver.frame)

    async def test_photo_receiver_lifetime(self):
        self.pair.origin = "https://visus.test"
        self.pair.devices["phone"] = "test"
        photos = self.core.photos
        for action in ("open", "approve", "close"):
            with self.assertRaises(web.HTTPForbidden):
                await self.core.handle("photo." + action, {}, False)
        for end in ("timeout", "back", "home", "revoke"):
            await self.core.handle("photo.open", {}, True)
            with self.assertRaises(ValueError):
                await self.core.handle("notification.show", {"text": "Other prompt"}, False)
            for width in (0, True, 1921, -3, 0.1):
                with self.assertRaises(ValueError):
                    photos.offer("phone", "test", {"width": width, "height": 1})
            offer = photos.offer("phone", "test", {"width": 1920, "height": 1080})
            identifier = offer["id"]
            with self.assertRaises(ValueError):
                photos.approve("stale")
            self.assertIsNone(photos.file)
            await self.core.handle("photo.approve", {"id": identifier}, True)
            path = Path(photos.file.name)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            photos.append("phone", identifier, 0, bytes(offer["chunk"]))
            if end == "timeout":
                photos.deadline = 0
                photos.expire()
            elif end == "home":
                await self.core.handle("app.home", {}, False)
            elif end == "back":
                await self.core.handle("photo.close", {"id": identifier}, True)
            else:
                await self.core.handle("remote.revoke", {}, True)
            self.assertFalse(path.exists())
            self.assertIsNone(photos.snapshot())

    async def test_interrupted_offer(self):
        receiver = self.core.photos
        self.addCleanup(receiver.close)
        async with await self.tls_client() as client:
            self.pair.issue()
            client.headers["Authorization"] = "Bearer " + self.pair.redeem(self.pair.code)
            for kind, body in (("photo", {"width": 1, "height": 1}),
                               ("video", {"bytes": 100}),
                               ("screen", {"format": "rgb24-deflate-960x540"})):
                endpoint = f"/api/v1/{kind}/offer"
                original = web.Request.json

                async def reopen(request):
                    data = await original(request)
                    receiver.close()
                    await self.core.handle(kind + ".open", {}, True)
                    return data

                # The old request is still in flight when the viewer
                # leaves and opens the same receiver again.
                await self.core.handle(kind + ".open", {}, True)
                with patch.object(web.Request, "json", reopen):
                    self.assertEqual((await client.post(endpoint, json=body)).status, 409)
                self.assertEqual(receiver.phase, "waiting")
                self.assertIsNone(receiver.owner)
                self.assertEqual((await client.post(endpoint, json=body)).status, 200)
                self.assertEqual(receiver.phase, "offered")
                receiver.close()

    async def test_photo_transport(self):
        runner = await self.runner(False)
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        host = "127.0.0.1:" + str(runner.addresses[0][1])
        self.pair.origin = "https://" + host
        async with aiohttp.ClientSession("http://" + host) as client:
            response = await client.get("/connection-check")
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertNotIn("#pair=", await response.text())
            endpoint = "/api/v1/photo/"
            async def offer():
                return await client.post(endpoint + "offer", json={"width": 2, "height": 1})
            self.assertEqual((await offer()).status, 401)
            def authorize():
                self.pair.issue()
                return "Bearer " + self.pair.redeem(self.pair.code)
            first = client.headers["Authorization"] = authorize()
            self.assertEqual((await offer()).status, 409)
            await self.core.handle("photo.open", {}, True)
            identifier = (await (await offer()).json())["id"]
            self.assertEqual((await offer()).status, 409)
            async def chunk(offset=0, pixels=b"abcdef"):
                return await client.post(endpoint + "chunk", data=pixels, headers={
                    "X-Visus-Photo": identifier, "X-Visus-Offset": str(offset)})
            self.assertEqual((await chunk()).status, 409)
            await self.core.handle("photo.approve", {"id": identifier}, True)
            self.addCleanup(self.core.photos.close)
            client.headers["Authorization"] = authorize()
            self.assertEqual((await chunk()).status, 410)
            self.assertEqual((await client.post(endpoint + "cancel", json={"id": identifier})).status, 410)
            client.headers["Authorization"] = first
            self.assertEqual((await chunk(1)).status, 409)
            self.assertEqual((await chunk(0, b"extra bytes")).status, 400)
            self.assertEqual((await chunk()).status, 200)
            self.assertEqual((await chunk()).status, 409)
            path = Path(self.core.photos.file.name)
            self.assertEqual(path.read_bytes(), b"P6\n2 1\n255\nabcdef")
            self.assertEqual((await client.post(endpoint + "cancel", json={"id": identifier})).status, 200)
            self.assertFalse(path.exists())
            # A delayed stop retry or chunk must not touch the next session.
            await self.core.handle("photo.open", {}, True)
            next_id = (await (await offer()).json())["id"]
            self.assertEqual((await client.post(endpoint + "cancel", json={"id": identifier})).status, 410)
            self.assertEqual((await chunk()).status, 410)
            self.assertEqual(self.core.photos.id, next_id)
            self.assertEqual(self.core.photos.phase, "offered")
            self.assertIsNone(self.core.photos.file)

    async def test_protected_prompts_refuse_panels_without_delaying_notices(self):
        panel = {"type": "ui", "focus": True, "text": "Test"}
        queue = asyncio.Queue()
        self.core.subscribers[queue] = True
        self.pair.origin = "https://visus.test"
        for prompt in ("pairing", "power"):
            if prompt == "pairing":
                self.pair.issue()
            else:
                await self.core.handle("power", {"command": "reboot"}, False)
            while not queue.empty():
                queue.get_nowait()
            for local in (True, False):
                for name, payload in (("overlay.show", panel),
                                      ("overlay.show", {"type": "confirmation", "text": "Test?"}),
                                      ("notification.show", {"text": "Test"})):
                    with self.subTest(prompt=prompt, local=local, name=name), self.assertRaises(ValueError):
                        await self.core.handle(name, payload, local)
            self.core.notify("network", "Test")
            await self.core.handle("handset.press", {"button": "menu"}, True)
            self.assertTrue(queue.empty())
            self.assertIsNone(self.core.overlay("status", {})["overlay"])
            if prompt == "pairing":
                self.assertTrue(self.pair.code)
                await self.core.handle("remote.cancel", {}, True)
            else:
                self.assertTrue(self.core.power_deadline)
                await self.core.handle("power.cancel", {}, True)
            self.assertTrue(queue.empty())
            result = await self.core.handle("overlay.show", panel, False)
            layer = result["overlay"]
            await self.core.handle("overlay.dismiss", {"id": layer["id"], "revision": 1}, True)

    async def test_notification_cannot_request_confirmation_or_replace_menu(self):
        with self.assertRaises(ValueError):
            await self.core.handle("notification.show", {"type": "confirmation", "text": "Approve?"}, False)
        await self.core.handle("input.key", {"key": "Menu"}, False)
        await self.menu_choice("TV controls…")
        await self.menu_choice("TV standby…")
        layer = self.core.overlay("status", {})["overlay"]
        ref = {"id": layer["id"], "revision": layer["revision"]}
        with self.assertRaises(ValueError):
            await self.core.handle("overlay.show", {"type": "ui", "focus": True, "text": "Test"}, False)
        with self.assertRaises(web.HTTPForbidden):
            await self.core.handle("overlay.dismiss", ref, False)
        result = await self.core.handle("notification.show", {"text": "Other notice"}, False)
        self.assertEqual(result["overlay"]["id"], ref["id"])
        await self.menu_choice("Cancel")
        self.assertIsNone(self.core.overlay("status", {})["overlay"])

    async def test_pairing_and_power_timeout_release_overlay_slot(self):
        self.pair.code = "expired"
        self.pair.expiry = self.core.power_deadline = 0
        panel = {"type": "confirmation", "text": "Test?"}
        layer = (await self.core.handle("overlay.show", panel, True))["overlay"]
        self.assertTrue(layer["focus"])
        with self.assertRaises(ValueError):
            await self.core.handle("overlay.show", panel, False)
        ref = {"id": layer["id"], "revision": 1, "component": "decision", "value": False}
        await self.core.handle("overlay.event", ref, True)
        with self.assertRaises(ValueError):
            await self.core.handle("overlay.event", ref, True)

    async def test_picks_are_local_and_respect_sensitive_prompts(self):
        payload = {"type": "picks", "focus": True, "components": [
            {"id": "pick", "kind": "recommendation", "text": "Demo"}]}
        with self.assertRaises(web.HTTPForbidden):
            await self.core.handle("overlay.show", payload, False)
        self.core.power_deadline = float("inf")
        with self.assertRaises(ValueError):
            await self.core.handle("overlay.show", payload, True)
        self.core.power_deadline = 0
        self.core.pairing.code = "mock"
        self.core.pairing.expiry = float("inf")
        with self.assertRaises(ValueError):
            await self.core.handle("overlay.show", payload, True)
        self.core.pairing.code = ""
        layer = (await self.core.handle("overlay.show", payload, True))["overlay"]
        ref = {"id": layer["id"], "revision": 1}
        for action in ("update", "dismiss"):
            with self.assertRaises(web.HTTPForbidden):
                await self.core.handle("overlay." + action, ref, False)
        await self.core.handle("overlay.dismiss", ref, True)

    async def test_home_interrupts_picks_and_rejects_late_selection(self):
        payload = {"type": "picks", "focus": True, "components": [
            {"id": "film", "kind": "recommendation", "text": "Demo"}]}
        layer = (await self.core.handle("overlay.show", payload, True))["overlay"]
        event = {"id": layer["id"], "revision": 1, "component": "film"}
        await self.core.handle("overlay.event", event, True)
        await self.core.handle("input.key", {"key": "Home"}, False)
        self.assertIsNone(self.core.overlay("status", {})["overlay"])
        replacement = (await self.core.handle("overlay.show", payload, True))["overlay"]
        with self.assertRaises(ValueError):
            await self.core.handle("overlay.event", event, True)
        self.assertEqual(self.core.overlay("status", {})["overlay"]["id"], replacement["id"])
        self.assertFalse(self.core.media.active)

    async def test_home_and_power(self):
        queue = asyncio.Queue()
        self.core.subscribers[queue] = True
        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client):
            await self.core.handle("app.launch", {"id": "jellyfin"}, False)
            self.assertEqual(self.core.media.active, "jellyfin")
            await self.core.handle("input.key", {"key": "Home"}, False)
            self.assertEqual(self.core.media.active, "")
        await self.core.handle("power", {"command": "poweroff"}, False)
        with self.assertRaises(web.HTTPForbidden):
            await self.core.handle("input.key", {"key": "Return"}, False)
        await self.core.handle("power.cancel", {}, True)
        with self.assertRaises(ValueError):
            await self.core.handle("input.key", {"key": "F12"}, False)

    async def test_browser_blocks_phone_and_does_not_redirect_menu_arrows(self):
        with self.assertRaises(web.HTTPForbidden):
            await self.core.handle("app.launch", {"id": "browser"}, False)
        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("handset.run", new_callable=AsyncMock) as send:
            await self.core.handle("app.launch", {"id": "browser"}, True)
            self.assertTrue((await self.core.snapshot())["fullBrowser"])
            for name, data in [("input.key", {"key": "Return"}), ("input.text", {"text": "dummy"}),
                               ("handset.browser", {"key": "Down"}), ("input.pointer", {"click": True}),
                               ("overlay.show", {"text": "dummy"}), ("app.home", {})]:
                with self.assertRaises(web.HTTPForbidden):
                    await self.core.handle(name, data, False)
            await self.core.handle("handset.press", {"button": "menu"}, True)
            self.assertEqual(self.core.handset.buttons[0], "address")
            await self.core.handle("handset.browser", {"key": "Down"}, True)
            send.assert_not_awaited()
            await self.menu_choice("Scroll down")
            send.assert_awaited_once_with("wtype", "-s", "65", "-k", "Page_Down", "-s", "20")
            await self.core.handle("handset.browser", {"key": "Left"}, True)
            send.assert_awaited_with("wtype", "-s", "65", "-M", "alt", "-k", "Left", "-m", "alt", "-s", "20")
            self.assertTrue(self.core.media.apps.full_browser)
            await self.core.handle("handset.press", {"button": "menu"}, True)
            await self.core.handle("handset.browser", {"key": "Escape"}, True)
            self.assertFalse(self.core.overlays.current)
            self.assertTrue(self.core.media.apps.full_browser)
            await self.core.handle("handset.browser", {"key": "Escape"}, True)
            self.assertEqual(send.await_count, 2)
            self.assertFalse((await self.core.snapshot())["fullBrowser"])

    async def test_provider_signin_is_local_and_profile_specific(self):
        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client) as spawn:
            for data in ({}, {"id": "youtube"}, {"id": "browser"}, {"id": "spotify"}, {"id": "jellyfin"},
                         {"id": "prime", "url": "https://example.org"}, {"id": "joyn", "approved": True}):
                with self.assertRaises(ValueError):
                    await self.core.handle("app.chromeSignIn", data, True)
            spawn.assert_not_called()
            for app, host in [("prime", "www.primevideo.com"), ("disney", "www.disneyplus.com"),
                              ("joyn", "www.joyn.at")]:
                with self.assertRaises(web.HTTPForbidden):
                    await self.core.handle("app.chromeSignIn", {"id": app}, False)
                await self.core.handle("app.chromeSignIn", {"id": app}, True)
                apps = self.core.media.apps
                self.assertTrue(apps.signing_in and apps.full_browser)
                self.assertIsNone(apps.navigation)
                self.assertEqual(spawn.call_args.args, ("sh", "--ozone-platform=wayland",
                    "--user-data-dir=" + str(apps.chrome / app), "--no-first-run",
                    "--no-default-browser-check", "https://" + host + "/"))
                with self.assertRaises(web.HTTPForbidden):
                    await self.core.handle("input.key", {"key": "Tab"}, False)
                with self.assertRaises(ValueError):
                    await self.core.handle("app.chromeSignIn", {"id": "prime"}, True)
                await self.core.handle("app.home", {}, True)
                self.assertFalse(apps.full_browser)

    async def test_spotify_signin_is_local_and_never_parked(self):
        with self.assertRaises(web.HTTPForbidden):
            await self.core.handle("app.spotifySignIn", {}, False)
        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("handset.run", new_callable=AsyncMock) as run:
            run.side_effect = lambda *args: json.dumps({"pid": self.core.media.apps.process.pid,
                                                       "address": "window"})
            await self.core.handle("app.spotifySignIn", {}, True)
            run.side_effect = None
            browser = self.core.media.apps.process
            run.return_value = json.dumps({"pid": browser.pid, "address": "window"})
            for name, data in [("input.key", {"key": "Tab"}), ("input.text", {"text": "dummy"}),
                               ("input.pointer", {"click": True}), ("overlay.show", {"text": "test"}),
                               ("app.launch", {"id": "spotify"})]:
                with self.assertRaises(web.HTTPForbidden):
                    await self.core.handle(name, data, False)
            for label, args in [("Next field", ["-k", "Tab"]),
                                ("Previous field", ["-M", "shift", "-k", "Tab", "-m", "shift"])]:
                await self.core.handle("handset.press", {"button": "menu"}, True)
                self.assertNotIn("keyboard", self.core.handset.buttons)
                self.assertNotIn("address", self.core.handset.buttons)
                self.assertIn("field", self.core.handset.buttons)
                self.assertIn("pointer", self.core.handset.buttons)
                await self.menu_choice(label)
                run.assert_awaited_with("wtype", "-s", "150", *args, "-s", "20")
            await self.core.handle("handset.press", {"button": "back"}, True)
            self.assertIsNotNone(browser.returncode)
            self.assertEqual(self.core.media.spotify_pid, 0)
            await self.core.handle("app.launch", {"id": "spotify"}, True)
            await self.core.handle("app.home", {}, True)
            pid = self.core.media.spotify_pid
            self.assertTrue(pid)
            with self.assertRaises(ValueError):
                await self.core.handle("app.spotifySignIn", {}, True)
            self.assertEqual(self.core.media.spotify_pid, pid)

    async def test_spotify_return_requires_same_local_menu_and_graceful_exit(self):
        apps = self.core.media.apps
        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch.object(self.core.handset, "chrome_window",
                return_value="fixture"), patch("media.run", return_value="error: not focused") as run:
            await self.core.handle("app.spotifySignIn", {}, True)
            session = apps.process
            with self.assertRaises(ValueError):
                await self.core.return_to_spotify(object())
            run.assert_not_awaited()
            await self.core.handle("handset.press", {"button": "menu"}, True)
            menu = self.core.handset
            event = dict(id=menu.menu_id, revision=1, component="buttons",
                         value=menu.buttons.index("returnSpotify"))
            with self.assertRaises(web.HTTPForbidden):
                await self.core.handle("overlay.event", event, False)
            await self.core.handle("overlay.event", event, True)
            self.assertIn(f"w.pid == {session.pid} ", run.await_args.args[-1])
            self.assertIs(apps.process, session)
            self.assertTrue(apps.signing_in)
            self.assertFalse(self.core.browser_starting)
            await self.core.handle("app.home", {}, True)

    async def test_spotify_first_control_after_delayed_focus(self):
        apps = self.core.media.apps
        observations = []

        async def focus(*args):
            self.assertEqual(args, ("hyprctl", "-j", "activewindow"))
            self.assertEqual(self.core.last_active, "spotify")
            observations.append(apps._signin_helper.returncode)
            if len(observations) == 1:
                raise RuntimeError("compositor busy")
            return json.dumps({"pid": -1 if len(observations) == 2 else apps.process.pid,
                               "address": "fixture", "title": "private dummy"})

        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("handset.run", side_effect=focus) as run, \
                patch("sys.stderr", new_callable=io.StringIO) as log:
            await self.core.handle("app.spotifySignIn", {}, True)
            self.assertEqual(observations, [None, None, None])
            self.assertIsNone(apps._signin_helper)
            run.side_effect = None
            run.return_value = '{"pid":-1,"title":"private dummy"}'
            with self.assertRaisesRegex(ValueError, "lost focus"):
                await self.core.handle("handset.press", {"button": "ok"}, True)
            self.assertTrue(apps.signing_in)
            await self.core.handle("handset.press", {"button": "back"}, True)
            self.assertFalse(apps.active)
        lines = log.getvalue().splitlines()
        self.assertEqual([line.split()[-1] for line in lines],
                         ["started", "startup-focus=matched", "helper-released", "first-control",
                     "focus-mismatch", "back-request", "window-close-fallback", "stop-requested", "signal=15"])
        self.assertNotIn("private dummy", log.getvalue())

    async def test_spotify_exit_during_focus_handoff(self):
        apps = self.core.media.apps

        async def lose_process(process):
            process.terminate()
            await process.wait()

        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch.object(self.core.handset, "chrome_window", lose_process), \
                patch("sys.stderr", new_callable=io.StringIO) as log:
            with self.assertRaisesRegex(ValueError, "exited during startup"):
                await self.core.handle("app.spotifySignIn", {}, True)
            self.assertIsNone(apps._signin_helper)
            self.assertFalse(self.core.last_active)
            self.assertFalse(apps.signing_in)
        self.assertIn("signal=15", log.getvalue())
        self.assertNotIn("stop-requested", log.getvalue())

    async def test_spotify_signin_ok_activates_page_but_not_through_keyboard(self):
        async def press(button, local=True):
            await self.core.handle("handset.press", {"button": button}, local)

        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("handset.run", new_callable=AsyncMock) as run, \
                patch("handset.input_event", new_callable=AsyncMock) as send:
            run.side_effect = RuntimeError("compositor unavailable")
            await self.core.handle("app.spotifySignIn", {}, True)
            self.assertIsNone(self.core.media.apps._signin_helper)
            run.side_effect = None
            browser = self.core.media.apps.process
            self.assertIsNone(self.core.media.apps.navigation)
            run.return_value = json.dumps({"pid": browser.pid, "address": "first"})
            for button in ("ok", "menu", "enter"):
                with self.assertRaises(web.HTTPForbidden):
                    await press(button, False)
            with self.assertRaises(ValueError):
                await press("enter")
            await press("ok")
            send.assert_awaited_once_with("key", {"key": "Return"})
            send.reset_mock()
            await self.core.handle("handset.browser", {"key": "Right"}, True)
            self.assertEqual(self.core.handset.buttons, ["field"])
            with patch.object(self.core, "emit") as emit:
                await press("ok")
                emit.assert_called_once_with("signin-ok", private=True, id=self.core.handset.menu_id)
            await press("back")
            self.assertFalse(self.core.overlays.current)
            await press("menu")
            run.return_value = json.dumps({"pid": browser.pid, "address": "second"})
            await self.menu_choice("Send Enter")
            run.return_value = "{}"
            await press("menu")
            self.assertNotIn("enter", self.core.handset.buttons)
            await press("menu")
            with self.assertRaises(ValueError):
                await press("ok")
            send.assert_not_awaited()
            run.return_value = json.dumps({"pid": browser.pid, "address": "first"})
            await press("menu")
            await self.menu_choice("Send Enter")
            send.assert_awaited_once_with("key", {"key": "Return"})

    async def test_spotify_original_does_not_replace_background_player(self):
        request = {"id": "spotify", "original": True}
        with self.assertRaises(web.HTTPForbidden):
            await self.core.handle("app.launch", request, False)
        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client):
            await self.core.handle("app.launch", request, True)
            self.assertIsNone(self.core.media.apps.navigation)
            await self.core.handle("app.home", {}, True)
            pid = self.core.media.spotify_pid
            self.assertTrue(pid)
            with self.assertRaises(ValueError):
                await self.core.handle("app.launch", request, True)
            self.assertEqual(self.core.media.spotify_pid, pid)
            await self.core.handle("app.launch", {"id": "spotify"}, False)
            self.assertEqual(self.core.media.apps.process.pid, pid)
            await self.core.handle("media.control", {"command": "stop"}, True)
            await self.core.handle("app.launch", {"id": "spotify"}, True)
            self.assertIsNotNone(self.core.media.apps.navigation)

    async def test_mpv_control_before_and_after_write(self):
        media = self.core.media
        media.player = Mock(returncode=None, wait=AsyncMock())
        calls = []

        async def ipc(reader, writer):
            calls.append(json.loads(await reader.readline()))
            if len(calls) == 1:
                writer.write(b'{"request_id":2,"error":"ignore"}\n{"request_id":1,"error":"success"}\n')
                await writer.drain()
            writer.close()

        with patch("mpris.dispatch") as dispatch, patch("media.run") as run:
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                await self.phone_media("playpause")
            async with await asyncio.start_unix_server(ipc, media.socket):
                await self.phone_media("playpause")
                with self.assertRaisesRegex(RuntimeError, "unknown"):
                    await self.phone_media("forward")
            self.assertEqual(calls, [{"request_id": 1, "command": ["cycle", "pause"]},
                                     {"request_id": 1, "command": ["seek", 10, "relative+exact"]}])
            dispatch.assert_not_awaited()
            run.assert_not_awaited()

    async def test_unavailable_or_unknown_never_uses_keys(self):
        from mpris import PlaybackError

        media = self.core.media
        media.apps.current = "jellyfin"
        media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
        async with await self.tls_client() as phone:
            self.pair.issue()
            phone.headers["Authorization"] = "Bearer " + self.pair.redeem(self.pair.code)
            for attempted in (False, True):
                with patch("mpris.dispatch", side_effect=PlaybackError(attempted)) as dispatch, patch("media.run") as run:
                    response = await phone.post("/api/v1/action", json={"action": "remote.media",
                        "data": {"command": "playpause", "mediaView": await self.phone_view()}})
                    self.assertEqual(response.status, 503)
                    error = (await response.json())["error"]
                    self.assertIn("unknown" if attempted else "unavailable", error)
                    self.assertEqual(self.core.overlay("status", {})["overlay"]["text"], error)
                    dispatch.assert_awaited_once()
                    run.assert_not_awaited()

    async def test_menu_opened_during_unavailable_control(self):
        from mpris import PlaybackError

        media = self.core.media
        media.apps.current = "jellyfin"
        media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())

        async def missing_mpris(*args):
            self.core.handset.menu()
            raise PlaybackError()

        with patch("mpris.dispatch", side_effect=missing_mpris), patch("media.run") as run:
            with self.assertRaises(PlaybackError):
                await self.phone_media("forward")
            run.assert_not_awaited()
            self.assertTrue(self.core.overlay("status", {})["overlay"]["focus"])

    async def test_youtube_seek_uses_native_timeline(self):
        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("mpris.dispatch") as run:
            await self.core.handle("app.launch", {"id": "youtube"}, False)
            for command in ("forward", "rewind"):
                result = await self.phone_media(command)
                self.assertIn("timeline", result["seekHint"])
                await self.core.handle("handset.press", {"button": command}, True)
                self.assertEqual(self.core.overlay("status", {})["overlay"]["text"], result["seekHint"])
            run.assert_not_awaited()
            await self.core.handle("handset.press", {"button": "playpause"}, True)
            run.assert_awaited_once_with(self.core.media.apps, "playpause", ANY)
            await self.core.handle("handset.press", {"button": "menu"}, True)
            self.assertIn("playpause", self.core.handset.buttons)
            self.assertNotIn("rewind", self.core.handset.buttons)
            self.assertNotIn("forward", self.core.handset.buttons)
            await self.core.handle("app.home", {}, True)
            await self.core.handle("app.launch", {"id": "jellyfin"}, False)
            await self.phone_media("forward")
            run.assert_awaited_with(self.core.media.apps, "forward", ANY)
            await self.core.handle("handset.press", {"button": "menu"}, True)
            self.assertIn("forward", self.core.handset.buttons)
            self.assertIn("rewind", self.core.handset.buttons)

    async def test_widget_play_and_pause_are_explicit(self):
        media = self.core.media
        media.apps.current = "spotify"
        browser = media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
        media.parked = True
        with patch("apps.Apps._status", return_value={}), patch("mpris.dispatch") as send:
            for command in ("pause", "play"):
                data = {"pid": browser.pid, "command": command}
                with self.assertRaises(web.HTTPForbidden):
                    await self.core.handle("spotify.control", data, False)
                with self.assertRaises(ValueError):
                    await self.core.handle("spotify.control", dict(data, pid=1234), True)
                with self.assertRaises((ValueError, KeyError)):
                    await self.phone_media(command)
                send.assert_not_awaited()
                async with media.lock:
                    waiting = asyncio.create_task(self.core.handle("spotify.control", data, True))
                    await asyncio.sleep(0)
                    self.assertFalse(waiting.done())
                await asyncio.wait_for(waiting, 1)
                send.assert_awaited_once_with(media.apps, command, ANY)
                send.reset_mock()
                media.parked = False
                with self.assertRaises(ValueError):
                    await self.core.handle("spotify.control", data, True)
                media.parked = True
                send.assert_not_awaited()

    async def test_spotify_widget_waiting_on_handoff(self):
        media = self.core.media
        with patch("apps.Apps._status", return_value={}), patch("mpris.dispatch") as send:
            for command in ("playpause", "play", "pause", "previous", "next", "stop"):
                with self.subTest(command=command):
                    send.reset_mock()
                    browser = media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
                    media.apps.current = "spotify"
                    media.parked = True
                    request = {"pid": browser.pid, "command": command}
                    async with media.lock:
                        browse = asyncio.create_task(self.core.handle("app.launch", {"id": "Music"}, False))
                        await asyncio.sleep(0)
                        pressed = asyncio.create_task(self.core.handle("spotify.control", request, True))
                        await asyncio.sleep(0)
                        self.assertFalse(pressed.done())
                    await asyncio.wait_for(browse, 1)
                    with self.assertRaises(ValueError):
                        await asyncio.wait_for(pressed, 1)
                    send.assert_not_awaited()
                    browser.terminate.assert_not_called()
                    self.assertEqual(media.spotify_pid, browser.pid)
                    # A new command with the same PID is still allowed.
                    await self.core.handle("app.home", {}, True)
                    await self.core.handle("spotify.control", request, True)
                    if command == "stop":
                        browser.terminate.assert_called_once_with()
                        self.assertEqual(media.spotify_pid, 0)
                    else:
                        send.assert_awaited_once_with(media.apps, command, ANY)

    async def test_spotify_widget_waiting_on_focus(self):
        media = self.core.media
        media.apps.current = "spotify"
        media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
        media.parked = True
        request = {"pid": 4242, "command": "playpause"}
        with patch("apps.Apps._status", return_value={}), patch("mpris.dispatch") as send:
            async with media.lock:
                pending = asyncio.create_task(self.core.handle("spotify.control", request, True))
                await asyncio.sleep(0)
                self.core.handset.menu()
                self.core.handset.menu()
            with self.assertRaises(ValueError):
                await asyncio.wait_for(pending, 1)
            send.assert_not_awaited()
            async with media.lock:
                fresh = asyncio.create_task(self.core.handle("spotify.control", request, True))
                await asyncio.sleep(0)
                self.core.notify("system", "Fixture")
            await asyncio.wait_for(fresh, 1)
            send.assert_awaited_once_with(media.apps, "playpause", ANY)

    async def test_spotify_home_resume_stop_and_switch(self):
        media = self.core.media
        async def launch(app):
            await self.core.handle("app.launch", {"id": app}, False)

        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("mpris.dispatch") as run:
            await launch("spotify")
            browser = self.core.media.apps.process
            for _ in range(2):
                await self.core.handle("app.home", {}, False)
                state = await self.core.snapshot()
                self.assertEqual(state["active"], "")
                self.assertEqual(state["spotifyPid"], browser.pid)
                with patch("server.run", new_callable=AsyncMock, return_value="Volume: 0.63"):
                    phone = await self.core.handle("remote.state", {}, False)
                    self.assertEqual(phone["background"], "spotify")
                    self.assertNotIn("spotifyPid", phone)
                self.assertEqual((await self.core.handle("app.status", {}, True))["active"], "spotify")
                self.assertIsNone(browser.returncode)
            with self.assertRaises(ValueError):
                await self.core.handle("app.reset", {"id": "spotify", "confirm": True}, True)
            await self.core.handle("handset.press", {"button": "playpause"}, True)
            run.assert_awaited_once_with(media.apps, "playpause", ANY)
            request = {"pid": browser.pid, "command": "next"}
            with self.assertRaises(web.HTTPForbidden):
                await self.core.handle("spotify.control", request, False)
            with self.assertRaises(ValueError):
                await self.core.handle("spotify.control", {"pid": browser.pid + 1, "command": "stop"}, True)
            await self.core.handle("spotify.control", request, True)
            run.assert_awaited_with(media.apps, "next", ANY)
            await launch("spotify")
            with self.assertRaises(ValueError):
                await self.core.handle("spotify.control", request, True)
            self.assertIs(self.core.media.apps.process, browser)
            self.assertEqual(self.core.media.active, "spotify")
            await self.core.handle("app.home", {}, True)
            await self.phone_media("stop")
            self.assertIsNotNone(browser.returncode)
            self.assertEqual(self.core.media.spotify_pid, 0)
            await launch("spotify")
            browser = self.core.media.apps.process
            await self.core.handle("app.home", {}, False)
            with patch("media.pause_spotify", return_value=None):
                await launch("jellyfin")
            self.assertIsNotNone(browser.returncode)
            self.assertEqual(self.core.media.active, "jellyfin")
            await self.core.handle("app.home", {}, True)

    async def test_spotify_handoff_pause_and_failure(self):
        from media import pause_spotify

        watch = Mock(open=AsyncMock(return_value=True), close=AsyncMock(), states=AsyncMock(), send=AsyncMock())
        watch.states.readline.side_effect = [
            b"Playing\n", b"Paused\n", b"Paused\n", b"Playing\n", b"Stopped\n"]
        with patch("mpris.Player", return_value=watch):
            self.assertIs(await pause_spotify(self.core.media.apps), watch)
            watch.send.assert_awaited_once_with("pause", watch.live)
            watch.send.reset_mock()
            self.assertIs(await pause_spotify(self.core.media.apps), watch)
            watch.send.assert_not_awaited()
            with self.assertRaises(RuntimeError):
                await pause_spotify(self.core.media.apps)
            watch.close.assert_awaited_once()

    async def test_home_during_spotify_repause(self):
        media = self.core.media
        for reply in (b"Paused\n", b"Stopped\n", b""):
            browser = Mock(pid=4242, returncode=None, wait=AsyncMock())
            browser.terminate.side_effect = lambda: setattr(browser, "returncode", 0)
            media.apps.current = "spotify"
            media.apps.process = browser
            media.parked = True
            watch = Mock(states=asyncio.StreamReader(), close=AsyncMock(), send=AsyncMock())
            started, release, completed = asyncio.Event(), asyncio.Event(), asyncio.Event()

            async def pause(*args):
                self.assertEqual(args, ("pause", watch.live))
                started.set()
                await release.wait()
                completed.set()
                if reply:
                    watch.states.feed_data(reply)
                else:
                    watch.states.feed_eof()

            with self.subTest(reply=reply), patch("media.pause_spotify", return_value=watch), \
                    patch.object(watch, "send", side_effect=pause) as command, patch("media.move_spotify") as move:
                await media.hold_music()
                watch.states.feed_data(b"Playing\n")
                await asyncio.wait_for(started.wait(), 1)
                home = asyncio.create_task(self.core.handle("app.home", {}, True))
                await asyncio.sleep(0)
                release.set()
                await asyncio.wait_for(home, 2)
                command.assert_awaited_once()
                self.assertTrue(completed.is_set(), "Home aborted the targeted pause")
                self.assertIsNone(media.held)
                self.assertIsNone(media.guard)
                if reply == b"Paused\n":
                    browser.terminate.assert_not_called()
                    move.assert_awaited_with(4242, hide=False)
                    self.assertEqual(media.spotify_pid, browser.pid)
                else:
                    browser.terminate.assert_called_once_with()
                    move.assert_awaited_once_with(4242, hide=True)
                    self.assertEqual(media.spotify_pid, 0)

    async def test_home_drains_queued_spotify_state(self):
        media = self.core.media
        for disconnected in (None, "eof", "read error"):
            browser = Mock(pid=4242, returncode=None, wait=AsyncMock())
            browser.terminate.side_effect = lambda: setattr(browser, "returncode", 0)
            media.apps.current = "spotify"
            media.apps.process = browser
            media.parked = True
            watch = Mock(states=asyncio.StreamReader(), close=AsyncMock(), send=AsyncMock())
            with self.subTest(disconnected=disconnected), patch("media.pause_spotify", return_value=watch), \
                    patch.object(watch, "send") as command, patch("media.move_spotify"):
                await media.hold_music()
                if disconnected == "read error":
                    watch.states.set_exception(OSError("watch lost"))
                elif disconnected:
                    watch.states.feed_eof()
                else:
                    watch.states.feed_data(b"Playing\nPaused\nPlaying\nPaused\n")
                # Home takes the media lock before the watch gets a turn.
                async with asyncio.timeout(2):
                    await self.core.handle("app.home", {}, True)
                self.assertIsNone(media.guard)
                self.assertIsNone(media.repause)
                self.assertIsNone(media.held)
                if disconnected:
                    browser.terminate.assert_called_once_with()
                    command.assert_not_awaited()
                else:
                    self.assertEqual(media.spotify_pid, browser.pid)
                    self.assertEqual(command.await_count, 2)
                    for call in command.await_args_list:
                        self.assertEqual(call.args, ("pause", watch.live))

    async def test_handoff_preserves_spotify_across_clients_and_local_files(self):
        media = self.core.media
        async def launch(app):
            await self.core.handle("app.launch", {"id": app}, False)

        def watch(pid):
            return Mock(states=asyncio.StreamReader(), close=AsyncMock(), send=AsyncMock())

        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("media.pause_spotify", side_effect=watch) as pause, \
                patch("media.move_spotify") as move, patch("mpris.dispatch") as run:
            await launch("spotify")
            browser = media.apps.process
            await self.core.handle("app.home", {}, False)
            await launch("Videos")
            pause.assert_not_awaited()
            await launch("youtube")
            await launch("jellyfin")
            pause.assert_awaited_once_with(media.held)
            move.assert_awaited_once_with(browser.pid, hide=True)
            self.assertEqual(media.spotify_pid, 0)
            self.assertIs(media.held.process, browser)
            for action, data in [("app.reset", {"id": "spotify", "confirm": True}),
                                 ("app.launch", {"id": "spotify", "original": True}),
                                 ("spotify.control", {"pid": browser.pid, "command": "playpause"})]:
                with self.assertRaises(ValueError):
                    await self.core.handle(action, data, True)
            await self.phone_media("playpause")
            run.assert_awaited_once_with(media.apps, "playpause", ANY)
            await self.phone_media("stop")
            self.assertEqual(media.spotify_pid, browser.pid)
            move.assert_awaited_with(browser.pid, hide=False)

            (self.root / "Videos").mkdir()
            (self.root / "Videos/movie.mp4").touch()
            with patch("media.which", return_value="mpv"):
                await self.core.handle("media.play", {"folder": "Videos", "file": "movie.mp4"}, True)
            self.assertEqual(media.active, "mpv")
            movie = media.player
            await launch("spotify")
            self.assertIsNotNone(movie.returncode)
            self.assertIs(media.apps.process, browser)
            self.assertIsNone(media.held)
            self.assertIsNone(media.guard)
            await launch("youtube")
            media.apps.process.terminate()
            await media.apps.process.wait()
            worker = asyncio.create_task(self.core.poll())
            try:
                async with asyncio.timeout(3):
                    while media.spotify_pid != browser.pid:
                        await asyncio.sleep(.05)
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
            self.assertIsNone(browser.returncode)
            self.assertEqual(run.await_count, 1)  # Core never resumes playback.

            # A failed watcher must not leave an uncontrolled hidden player.
            await launch("youtube")
            media.watch.states.feed_eof()
            await asyncio.wait_for(media.guard, 3)
            self.assertIsNotNone(browser.returncode)
            self.assertIsNone(media.held)
            self.assertEqual(media.active, "youtube")

    async def test_missing_client_feedback(self):
        import client
        import transport

        class Request(dict):
            path = "/api/v1/action"
            content_type = "application/json"
            host = "receiver.invalid"
            headers = {"Authorization": "Bearer fixture"}

        self.pair.origin = "https://receiver.invalid"
        self.pair.devices = {transport.digest("fixture"): "Test"}
        missing = b'{"error": "App not installed. Check Settings \\u2192 Applications."}'
        generic = b'{"error": "Unsupported or invalid request"}'
        for local in (True, False):
            app = application(self.core, self.root, local)
            handler = next(r.handler for r in app.router.routes() if r.resource.canonical == Request.path)

            async def post(action, **data):
                request = Request()
                request.match_info = Mock(handler=handler)
                request.json = AsyncMock(return_value=dict(action=action, data=data))
                return await app.middlewares[0](request, handler)

            with patch("transport.same_user", return_value=True), patch("apps.shutil.which", return_value=None), \
                    patch("apps.Apps._start") as spawn:
                status = json.loads((await post("app.status")).body)
                self.assertFalse(any(row["installed"] for row in status["apps"]))
                self.assertEqual("server" in status, local)
                for target in ("jellyfin", "youtube"):
                    response = await post("app.launch", id=target)
                    self.assertEqual((response.status, response.body), (400, missing))
                for data in ({"id": "unknown"}, {"id": "youtube", "extra": True}):
                    response = await post("app.launch", **data)
                    self.assertEqual((response.status, response.body), (400, generic))
                with patch("media.require_client", side_effect=ValueError("Client not installed")):
                    self.assertEqual((await post("app.launch", id="youtube")).body, generic)
                if local:
                    self.assertEqual((await post("app.chromeSignIn", id="prime")).body, generic)
                else:
                    for data in ({"id": "browser"}, {"id": "spotify", "original": True}):
                        with self.assertRaises(web.HTTPForbidden):
                            await post("app.launch", **data)
                spawn.assert_not_awaited()

        # Old callers still get the response on stdout and test zero/nonzero.
        for action, code, payload, expected in (
            ("app.launch", 400, missing, 42), ("app.launch", 400, generic, 1),
            ("app.launch", 400, missing + b"\n", 1), ("app.launch", 400, missing[:-1], 1),
            ("app.launch", 400, missing[:-1] + b', "extra": true}', 1),
            ("app.launch", 403, missing, 1), ("app.launch", 503, missing, 1),
            ("app.home", 400, missing, 1), ("app.launch", 200, b"{}", 0),
        ):
            with self.subTest(action=action, code=code, expected=expected), patch.object(client, "Local") as conn, \
                    patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root)), patch.object(sys, "stdout", io.StringIO()) as out, \
                    patch.object(sys, "argv", ["visusctl", action, '{"id":"youtube"}']):
                response = conn.return_value.getresponse.return_value
                response.status = code
                response.read.return_value = payload
                result = client.main()
                self.assertEqual(result, expected)
                self.assertEqual(bool(result), code != 200)
                self.assertEqual(out.getvalue(), payload.decode() + "\n")
                conn.return_value.request.assert_called_once()

    async def test_missing_client_keeps_local_player_until_a_real_switch(self):
        media = self.core.media
        media.player = movie = Mock(returncode=None, wait=AsyncMock())
        media.title = "Fixture"
        media.socket.touch()
        view = await self.phone_view()
        handoff = self.core.handoff

        async def start(app, *args):
            movie.terminate.assert_called_once_with()
            media.apps.current = app
            media.apps.process = Mock(returncode=None, wait=AsyncMock())

        with patch("apps.Apps._status", return_value={}), patch.object(media.apps, "_start", side_effect=start) as spawn:
            for app, binary, local in (("youtube", "google-chrome-stable", False), ("jellyfin", "jellyfin-desktop", True)):
                with patch("apps.shutil.which", return_value=None) as lookup:
                    async with media.lock:
                        launch = asyncio.create_task(self.core.handle("app.launch", {"id": app}, local))
                        await asyncio.sleep(0)
                        lookup.assert_not_called()
                    with self.assertRaisesRegex(ValueError, "Client not installed"):
                        await launch
                    lookup.assert_called_once_with(binary)
                self.assertIs(media.player, movie)
                movie.terminate.assert_not_called()
                self.assertEqual(media.title, "Fixture")
                self.assertTrue(media.socket.exists())
                self.assertEqual(await self.phone_view(), view)
                self.assertEqual(self.core.handoff, handoff)
                spawn.assert_not_awaited()

            with patch("apps.shutil.which", return_value="jellyfin-desktop"):
                await self.core.handle("app.launch", {"id": "jellyfin"}, True)
            self.assertEqual(media.active, "jellyfin")
            self.assertEqual(self.core.handoff, handoff + 1)
            self.assertFalse(media.socket.exists())
            self.assertNotEqual(await self.phone_view(), view)
            with patch("apps.shutil.which", return_value=None) as lookup:
                await self.core.handle("app.launch", {"id": "jellyfin"}, False)
                lookup.assert_not_called()
            spawn.assert_awaited_once()
            self.assertEqual(self.core.handoff, handoff + 2)

    async def test_unknown_launch_preserves_active_share(self):
        receiver = self.core.photos
        self.addCleanup(receiver.close)
        for local in (True, False):
            for destination in ("youtube", "Videos"):
                with self.subTest(local=local, destination=destination), \
                        patch.object(self.core.media, "launch") as launch, \
                        patch.object(self.core.media, "home") as home, \
                        patch("apps.Apps._status", return_value={}):
                    receiver.open()
                    offer = receiver.offer("fixture", "Test", {"width": 1, "height": 1})
                    receiver.approve(offer["id"])
                    receiver.append("fixture", offer["id"], 0, b"RGB")
                    self.assertEqual(receiver.phase, "showing")
                    snapshot, deadline = receiver.snapshot(), receiver.deadline
                    file, handoff = receiver.file, self.core.handoff
                    view = await self.phone_view()

                    # Preserve original-player policy ahead of ID validation.
                    error = ValueError if local else web.HTTPForbidden
                    with self.assertRaises(error) as invalid:
                        await self.core.handle("app.launch", {"id": "unknown", "original": True}, local)
                    if local:
                        self.assertEqual(str(invalid.exception), "Invalid original player request")
                    with self.assertRaises(ValueError) as unknown:
                        await self.core.handle("app.launch", {"id": "unknown"}, local)
                    self.assertEqual(unknown.exception.args, ())
                    self.assertEqual(receiver.snapshot(), snapshot)
                    self.assertEqual(receiver.deadline, deadline)
                    self.assertEqual(receiver.owner, "fixture")
                    self.assertIs(receiver.file, file)
                    self.assertFalse(file.closed)
                    self.assertEqual(self.core.handoff, handoff)
                    self.assertEqual(await self.phone_view(), view)
                    launch.assert_not_awaited()
                    home.assert_not_awaited()

                    await self.core.handle("app.launch", {"id": destination}, local)
                    self.assertIsNone(receiver.snapshot())
                    self.assertTrue(file.closed)
                    self.assertEqual(self.core.handoff, handoff + 1)
                    self.assertNotEqual(await self.phone_view(), view)
                    if destination == "youtube":
                        launch.assert_awaited_once_with({"id": "youtube"})
                        home.assert_not_awaited()
                    else:
                        home.assert_awaited_once_with(keep_music=True)
                        launch.assert_not_awaited()

    async def test_missing_client_dismisses_receiver_but_keeps_parked_music(self):
        media, receiver = self.core.media, self.core.photos
        media.apps.current = "spotify"
        media.apps.process = browser = Mock(pid=4242, returncode=None, wait=AsyncMock())
        media.parked = True
        self.pair.origin = "https://visus.test"
        self.pair.devices = {"fixture": "2026-01-01"}
        await self.core.handle("photo.open", {}, True)
        receiver.offer("fixture", "Test", {"width": 1, "height": 1})
        view = await self.phone_view()
        handoff = self.core.handoff

        def missing(binary):
            self.assertTrue(media.lock.locked())
            self.assertFalse(receiver.phase)
            self.assertFalse(receiver.id)
            self.assertIsNone(receiver.owner)
            return None

        with patch("apps.shutil.which", side_effect=missing), patch("apps.Apps._status", return_value={}), \
                patch("media.pause_spotify", return_value=None) as pause, patch("apps.Apps._start") as spawn:
            with self.assertRaisesRegex(ValueError, "Client not installed"):
                await self.core.handle("app.launch", {"id": "youtube"}, False)
            self.assertIsNone(receiver.snapshot())
            self.assertNotEqual(await self.phone_view(), view)
            self.assertEqual(self.core.handoff, handoff)
            self.assertEqual(media.spotify_pid, browser.pid)
            pause.assert_not_awaited()
            await self.core.handle("app.launch", {"id": "spotify"}, True)
            self.assertEqual(media.active, "spotify")
            self.assertIs(media.apps.process, browser)
            browser.terminate.assert_not_called()
            spawn.assert_not_awaited()

    async def test_missing_client_keeps_foreground_and_held_music(self):
        media = self.core.media
        media.apps.current = "spotify"
        media.apps.process = browser = Mock(pid=4242, returncode=None, wait=AsyncMock())
        watch = Mock(states=asyncio.StreamReader(), close=AsyncMock())
        with patch("apps.shutil.which", return_value=None), patch("apps.Apps._status", return_value={}), \
                patch("media.pause_spotify", return_value=watch) as pause, patch("media.move_spotify") as move, \
                patch("apps.Apps._start") as spawn:
            with self.assertRaisesRegex(ValueError, "Client not installed"):
                await self.core.handle("app.launch", {"id": "jellyfin"}, True)
            pause.assert_not_awaited()
            self.assertEqual(media.active, "spotify")
            async with media.lock:
                await media.hold_music()
            media.apps.current = "youtube"
            media.apps.process = movie = Mock(returncode=None, wait=AsyncMock())
            guard = media.guard
            view = await self.phone_view()
            with self.assertRaisesRegex(ValueError, "Client not installed"):
                await self.core.handle("app.launch", {"id": "jellyfin"}, False)
            self.assertEqual(await self.phone_view(), view)
            self.assertIs(media.apps.process, movie)
            movie.terminate.assert_not_called()
            self.assertIs(media.held.process, browser)
            self.assertIs(media.guard, guard)
            watch.close.assert_not_awaited()
            move.assert_awaited_once_with(browser.pid, hide=True)
            await self.core.handle("app.launch", {"id": "spotify"}, False)
            self.assertIs(media.apps.process, browser)
            self.assertEqual(media.active, "spotify")
            movie.terminate.assert_called_once_with()
            watch.close.assert_awaited_once()
            move.assert_awaited_with(browser.pid, hide=False)
            spawn.assert_not_awaited()

    async def test_missing_spotify_with_lost_held_watch(self):
        media = self.core.media
        for loss in ("eof", "read error", "owner", "pause failed"):
            watch = Mock(states=asyncio.StreamReader(), close=AsyncMock(), send=AsyncMock())
            watch.live.return_value = True
            media.apps.current = "spotify"
            media.apps.process = browser = Mock(pid=4242, returncode=None, wait=AsyncMock())
            with self.subTest(loss=loss), patch("media.pause_spotify", return_value=watch), \
                    patch("media.move_spotify") as move, patch("apps.shutil.which", return_value=None), \
                    patch("apps.Apps._start") as spawn:
                await media.hold_music()
                guard = media.guard
                media.apps.current = "jellyfin"
                media.apps.process = movie = Mock(returncode=None, wait=AsyncMock())
                handoff = self.core.handoff
                # The launch gets the lock before the guard can retire Spotify.
                async with media.lock:
                    launch = asyncio.create_task(self.core.handle("app.launch", {"id": "spotify"}, False))
                    await asyncio.sleep(0)
                    if loss == "read error":
                        watch.states.set_exception(OSError("watch lost"))
                    elif loss == "pause failed":
                        watch.states.feed_data(b"Playing\nStopped\n")
                        await asyncio.sleep(0)
                        with self.assertRaisesRegex(RuntimeError, "did not confirm pause"):
                            await media.repause
                    else:
                        if loss == "owner":
                            watch.live.return_value = False
                            watch.states.feed_data(b"Paused\n")  # Buffered: not at_eof yet.
                        watch.states.feed_eof()
                with self.assertRaisesRegex(ValueError, "Client not installed"):
                    await launch
                await asyncio.wait_for(guard, 1)
                self.assertIsNone(media.held)
                browser.terminate.assert_called_once_with()
                watch.close.assert_awaited_once()
                move.assert_awaited_once_with(browser.pid, hide=True)
                spawn.assert_not_awaited()
                self.assertEqual(self.core.handoff, handoff)
                self.assertIs(media.apps.process, movie)
                movie.terminate.assert_not_called()
                await media.apps.close()

    async def test_failed_switch_does_not_mix_or_orphan_players(self):
        media = self.core.media
        watch = Mock(states=asyncio.StreamReader(), close=AsyncMock(), send=AsyncMock())
        with patch("apps.executable", return_value="sh"), patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("media.move_spotify") as move, \
                patch("media.pause_spotify", side_effect=TimeoutError) as pause:
            await self.core.handle("app.launch", {"id": "spotify"}, True)
            browser = media.apps.process
            with self.assertRaises(TimeoutError):
                await self.core.handle("app.launch", {"id": "netflix"}, False)
            self.assertIs(media.apps.process, browser)
            move.assert_not_awaited()
            pause.side_effect = None
            pause.return_value = watch
            # Available before the handoff, gone by the final launch check.
            with patch("apps.shutil.which", side_effect=["sh", None]), \
                    self.assertRaisesRegex(ValueError, "Client not installed"):
                await self.core.handle("app.launch", {"id": "netflix"}, False)
            self.assertEqual(media.spotify_pid, browser.pid)
            watch.close.assert_awaited_once()
            self.assertIsNone(media.held)

    async def test_phone_view_before_delivery(self):
        media = self.core.media
        media.apps.current = "spotify"
        media.parked = True
        media.apps.process = original = Mock(pid=4242, returncode=None, wait=AsyncMock())
        view = await self.phone_view()
        self.assertEqual(await self.phone_view(), view)
        with (patch.object(media, "home") as home, patch.object(media, "control") as control,
              patch.object(media.apps, "_status", return_value={})):
            for change in ("same-pid", "other-app", "foreground", "exit", "handoff"):
                with self.subTest(change=change):
                    media.apps.current = "joyn" if change == "other-app" else "spotify"
                    media.parked = change != "foreground"
                    media.apps.process = original if change in ("foreground", "handoff") else Mock(
                        pid=4242, returncode=0 if change == "exit" else None, wait=AsyncMock())
                    if change == "handoff":
                        self.core.handoff += 1
                    for command in ("stop", "playpause", "previous", "next", "rewind", "forward"):
                        with self.assertRaises(web.HTTPConflict):
                            await self.phone_media(command, view)
                        with self.assertRaises(web.HTTPConflict):
                            await self.core.handle("media.control", {"command": command}, False)
                    home.assert_not_awaited()
                    control.assert_not_awaited()
                    media.apps.current, media.parked, media.apps.process = "spotify", True, original
                    view = await self.phone_view()
            for data in ({}, {"command": "stop"}, {"command": "stop", "mediaView": view, "id": 0}):
                with self.assertRaises(ValueError):
                    await self.core.handle("remote.media", data, False)
            for bad in (None, False, [], "", "not-current"):
                with self.assertRaises(web.HTTPConflict):
                    await self.core.handle("remote.media", {"command": "stop", "mediaView": bad}, False)
            home.assert_not_awaited()
            for command in ("playpause", "previous", "next", "rewind", "forward"):
                result = await self.phone_media(command, view)
                self.assertEqual(result["mediaView"], view)
                control.assert_awaited_once()
                self.assertEqual(control.await_args.args, (command,))
                control.reset_mock()
            await self.phone_media("stop", view)
            home.assert_awaited_once()
            with self.assertRaises(web.HTTPConflict):
                await self.phone_media("stop", view)
            home.assert_awaited_once()

    async def test_phone_stop_review_boundaries(self):
        from transport import FilmSession

        async def choose():
            session = self.core.films = FilmSession(self.core)
            session.id = "fixture"
            session.ws = Mock(closed=False, prepared=False, send_json=AsyncMock())
            session.limit(90)
            await session.choose({"id": session.id, "mood": 0})
            self.addCleanup(session.finish)
            return session

        media = self.core.media
        media.apps.current = "spotify"
        media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
        media.parked = True
        with patch.object(media, "home") as home, patch.object(media, "control") as control:
            before = await self.phone_view()
            first = await choose()
            with self.assertRaises(web.HTTPConflict):
                await self.core.handle("media.control", {"command": "stop"}, False)
            with self.assertRaises(web.HTTPConflict):
                await self.phone_media("stop", before)
            self.assertIs(self.core.films, first)
            during = await self.phone_view()
            first.finish()
            with self.assertRaises(web.HTTPConflict):
                await self.phone_media("stop", during)
            second = await choose()
            with self.assertRaises(web.HTTPConflict):
                await self.phone_media("stop", during)
            self.assertIs(self.core.films, second)
            # Review Stop retains priority even while another controller holds the lock.
            async with media.lock:
                await asyncio.wait_for(self.phone_media("stop"), 1)
            self.assertIsNone(self.core.films)
            # No intervening read: a review starts and ends before the
            # waiter resumes. Same parked process, different Stop context.
            for command in ("stop", "playpause"):
                old = await self.phone_view()
                async with media.lock:
                    waiting = asyncio.create_task(self.phone_media(command, old))
                    await asyncio.sleep(0)
                    self.assertFalse(waiting.done())
                (await choose()).finish()
                with self.assertRaises(web.HTTPConflict):
                    await waiting
                with self.assertRaises(web.HTTPConflict):
                    await self.phone_media("stop", old)
            home.assert_not_awaited()
            control.assert_not_awaited()

    async def test_phone_feedback_without_system_or_pairing_details(self):
        with patch("server.run", new_callable=AsyncMock) as run:
            run.return_value = "Volume: 0.63 [MUTED]"
            state = await self.core.handle("remote.state", {}, False)
            self.assertRegex(state.pop("mediaView"), r"^[0-9a-f]{32}$")
            self.assertEqual(state, {"active": "", "volume": {"percent": 63, "muted": True},
                                     "confirmPower": False, "background": ""})
            run.side_effect = OSError()
            self.assertIsNone((await self.core.handle("remote.state", {}, False))["volume"])
            with self.assertRaises(web.HTTPForbidden):
                await self.core.handle("remote.status", {}, False)

    async def menu_choice(self, label):
        overlay = self.core.overlays.handle("status", {})["overlay"]
        index = overlay["components"][0]["items"].index(label)
        event = dict(id=overlay["id"], revision=1, component="buttons", value=index)
        await self.core.handle("overlay.event", event, True)
        return event

    async def test_dashboard_media_during_sharing(self):
        media, receiver = self.core.media, self.core.photos
        self.pair.origin = "https://visus.test"
        self.pair.devices = {"fixture": "2026-01-01"}
        file = {"folder": "Music", "file": "fixture.flac"}
        with patch("apps.Apps._status", return_value={}), patch.object(media, "play", new_callable=AsyncMock) as play:
            for kind, data in (("photo", {"width": 1, "height": 1}), ("video", {"bytes": 64}),
                               ("screen", {"format": "rgb24-deflate-960x540"})):
                for phase in ("waiting", "offered"):
                    with self.subTest(kind=kind, phase=phase):
                        await self.core.handle(kind + ".open", {}, True)
                        if phase == "offered":
                            receiver.offer("fixture", "Test", data)
                        snapshot = receiver.snapshot()
                        try:
                            with self.assertRaises(ValueError):
                                await self.core.handle("media.play", file, True)
                            self.assertEqual(receiver.snapshot(), snapshot)
                            play.assert_not_awaited()
                        finally:
                            receiver.close()
            await self.core.handle("media.play", file, True)
            play.assert_awaited_once_with(file)

    async def test_widget_during_photo_approval(self):
        media, receiver = self.core.media, self.core.photos
        media.apps.current = "spotify"
        media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
        media.parked = True
        self.pair.origin = "https://visus.test"
        self.pair.devices = {"fixture": "2026-01-01"}
        await self.core.handle("photo.open", {}, True)
        receiver.offer("fixture", "Test", {"width": 1, "height": 1})
        snapshot = receiver.snapshot()
        with patch("apps.Apps._status", return_value={}), patch("mpris.dispatch") as send:
            for command in ("playpause", "stop"):
                with self.subTest(command=command):
                    with self.assertRaises(ValueError):
                        await self.core.handle("spotify.control", {"pid": 4242, "command": command}, True)
                    self.assertEqual(receiver.snapshot(), snapshot)
                    self.assertEqual(media.spotify_pid, 4242)
                    send.assert_not_awaited()
            await self.core.handle("photo.close", {"id": snapshot["id"]}, True)
            await self.core.handle("spotify.control", {"pid": 4242, "command": "playpause"}, True)
            send.assert_awaited_once_with(media.apps, "playpause", ANY)

    async def test_dashboard_media_during_power_request(self):
        media = self.core.media
        self.core.subscribers[asyncio.Queue()] = True
        media.apps.current = "spotify"
        media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
        media.parked = True
        data = {"folder": "Videos", "file": "fixture.mp4"}
        with patch("apps.Apps._status", return_value={}), patch.object(media, "play", new_callable=AsyncMock) as play:
            await self.core.handle("power", {"command": "reboot"}, False)
            deadline = self.core.power_deadline
            with self.assertRaises(ValueError):
                await self.core.handle("media.play", data, True)
            with self.assertRaises(ValueError):
                await self.core.handle("spotify.control", {"pid": 4242, "command": "stop"}, True)
            play.assert_not_awaited()
            self.assertEqual(self.core.power_deadline, deadline)
            self.assertEqual(media.spotify_pid, 4242)
            await self.core.handle("power.cancel", {}, True)
            await self.core.handle("media.play", data, True)
            play.assert_awaited_once_with(data)

    async def test_sharing_at_media_lock_release(self):
        media = self.core.media
        self.pair.origin = "https://visus.test"
        self.pair.devices = {"fixture": "2026-01-01"}
        data = {"folder": "Music", "file": "fixture.flac"}
        with patch("apps.Apps._status", return_value={}), patch.object(media, "play", new_callable=AsyncMock) as play:
            for close in (False, True):
                with self.subTest(close=close):
                    async with media.lock:
                        start = asyncio.create_task(self.core.handle("media.play", data, True))
                        await asyncio.sleep(0)
                        self.assertFalse(start.done())
                    # The lock is free before its first waiter resumes.
                    await self.core.handle("photo.open", {}, True)
                    session = self.core.photos.snapshot()
                    if close:
                        await self.core.handle("photo.close", {"id": session["id"]}, True)
                    with self.assertRaises(ValueError):
                        await asyncio.wait_for(start, 1)
                    self.assertEqual(self.core.photos.snapshot(), None if close else session)
                    self.core.photos.close()
                    play.assert_not_awaited()
            await self.core.handle("media.play", data, True)
            play.assert_awaited_once_with(data)

    async def test_file_waiting_on_focus(self):
        media = self.core.media
        data = {"folder": "Videos", "file": "fixture.mp4"}
        with patch("apps.Apps._status", return_value={}), patch.object(media, "play", new_callable=AsyncMock) as play:
            for change in ("menu", "dismissed", "already open", "notice"):
                with self.subTest(change=change):
                    play.reset_mock()
                    self.core.overlays.deadline = 0
                    if change == "already open":
                        self.core.handset.menu()
                    async with media.lock:
                        start = asyncio.create_task(self.core.handle("media.play", data, True))
                        await asyncio.sleep(0)
                        if change == "notice":
                            self.core.notify("system", "Fixture")
                        elif change != "already open":
                            self.core.handset.menu()
                            if change == "dismissed":
                                self.core.handset.menu()
                    if change == "notice":
                        await asyncio.wait_for(start, 1)
                        play.assert_awaited_once_with(data)
                    else:
                        with self.assertRaises(ValueError):
                            await asyncio.wait_for(start, 1)
                        play.assert_not_awaited()
                        panel = self.core.overlay("status", {})["overlay"]
                        if change != "dismissed":
                            self.assertEqual(panel["id"], self.core.handset.menu_id)
                            self.core.handset.menu()
                        else:
                            self.assertIsNone(panel)
            play.reset_mock()
            self.core.handset.menu()
            self.assertTrue(self.core.player_keys_blocked())
            self.core.overlays.deadline = 0
            self.assertFalse(self.core.player_keys_blocked())
            await self.core.handle("media.play", data, True)
            play.assert_awaited_once_with(data)

    async def test_file_waiting_on_handoff(self):
        media = self.core.media
        data = {"folder": "Videos", "file": "fixture.mp4"}

        async def open_client(request):
            media.apps.current = request["id"]
            media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())

        actions = (("app.home", {}), ("app.launch", {"id": "Music"}),
                   ("remote.media", {"command": "stop"}), ("app.launch", {"id": "jellyfin"}))
        with patch("apps.Apps._status", return_value={}), patch.object(media, "launch", side_effect=open_client), \
                patch.object(media, "play", new_callable=AsyncMock) as play:
            for action, request in actions:
                with self.subTest(action=action, request=request):
                    if action == "remote.media":
                        request = dict(request, mediaView=await self.phone_view())
                    async with media.lock:
                        switch = asyncio.create_task(self.core.handle(action, request, False))
                        await asyncio.sleep(0)
                        start = asyncio.create_task(self.core.handle("media.play", data, True))
                        await asyncio.sleep(0)
                        self.assertFalse(start.done())
                    await asyncio.wait_for(switch, 1)
                    with self.assertRaisesRegex(ValueError, "Player changed"):
                        await asyncio.wait_for(start, 1)
                    play.assert_not_awaited()
            self.assertEqual(media.active, "jellyfin")
            await self.core.handle("app.home", {}, True)
            # Ordinary contention alone is not a switch. A fresh request
            # after Home can still proceed once the lock becomes available.
            async with media.lock:
                fresh = asyncio.create_task(self.core.handle("media.play", data, True))
                await asyncio.sleep(0)
                self.assertFalse(fresh.done())
            await asyncio.wait_for(fresh, 1)
            play.assert_awaited_once_with(data)

    async def test_missing_file_or_player_keeps_playback(self):
        media = self.core.media
        previous = media.player = Mock(returncode=None, wait=AsyncMock())
        media.title = "Prior"
        data = {"folder": "Videos", "file": "fixture.mp4"}
        (self.root / "Videos").mkdir()
        handoff = self.core.handoff
        with patch("media.which", return_value=None) as lookup, \
                patch("media.asyncio.create_subprocess_exec") as spawn, \
                patch.object(self.core, "notify") as notice:
            with self.assertRaises(ValueError):
                await self.core.handle("media.play", data, True)
            lookup.assert_not_called()
            notice.assert_not_called()
            (self.root / "Videos" / data["file"]).touch()
            with self.assertRaises(FileNotFoundError) as failure:
                await self.core.handle("media.play", data, True)
            self.assertEqual(failure.exception.filename, "mpv")
            lookup.assert_called_once_with("mpv")
            notice.assert_called_once_with("system", "Local player unavailable")
            spawn.assert_not_awaited()
        previous.terminate.assert_not_called()
        self.assertIs(media.player, previous)
        self.assertEqual(media.title, "Prior")
        self.assertEqual(self.core.handoff, handoff)

    async def test_missing_mpv_before_and_after_music_handoff(self):
        media = self.core.media
        browser = media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
        media.apps.current = "spotify"
        media.parked = True
        data = {"folder": "Music", "file": "fixture.flac"}
        (self.root / "Music").mkdir()
        (self.root / "Music" / data["file"]).touch()
        handoff = self.core.handoff
        watch = Mock(states=asyncio.StreamReader(), close=AsyncMock())
        with patch("media.which", side_effect=[None, "mpv"]) as lookup, \
                patch("media.pause_spotify", return_value=watch) as pause, \
                patch("media.move_spotify") as move, \
                patch("media.asyncio.create_subprocess_exec", side_effect=FileNotFoundError(
                    2, "Synthetic launch failure", "mpv")) as spawn:
            with self.assertRaises(FileNotFoundError):
                await self.core.handle("media.play", data, True)
            pause.assert_not_awaited()
            move.assert_not_awaited()
            spawn.assert_not_awaited()
            self.assertEqual(media.spotify_pid, browser.pid)
            self.assertEqual(self.core.handoff, handoff)
            # A fresh selection passes lookup, but the executable disappears.
            with self.assertRaises(FileNotFoundError):
                await self.core.handle("media.play", data, True)
            self.assertEqual(lookup.call_count, 2)
            pause.assert_awaited_once()
            spawn.assert_awaited_once()
            self.assertEqual(spawn.await_args.args[0], "mpv")
            self.assertEqual([call.kwargs["hide"] for call in move.await_args_list], [True, False])
            watch.close.assert_awaited_once()
        self.assertEqual(self.core.overlays.current["text"], "Local player unavailable")
        self.assertIs(media.apps.process, browser)
        browser.terminate.assert_not_called()
        self.assertEqual(media.spotify_pid, browser.pid)
        self.assertIsNone(media.held)
        self.assertEqual(self.core.handoff, handoff)

    async def test_file_waiting_during_spawn_and_exit(self):
        data = {"folder": "Videos", "file": "fixture.mp4"}
        (self.root / "Videos").mkdir()
        (self.root / "Videos" / data["file"]).touch()
        started, release = asyncio.Event(), asyncio.Event()
        movie = Mock(returncode=None, wait=AsyncMock())

        async def spawn(*args, **kwargs):
            self.assertEqual(args[0], "mpv")
            started.set()
            await release.wait()
            return movie

        handoff = self.core.handoff
        with patch("apps.Apps._status", return_value={}), patch("media.which", return_value="mpv") as lookup, \
                patch("media.asyncio.create_subprocess_exec", side_effect=spawn) as launch:
            first = asyncio.create_task(self.core.handle("media.play", data, True))
            await asyncio.wait_for(started.wait(), 1)
            duplicate = asyncio.create_task(self.core.handle("media.play", data, True))
            await asyncio.sleep(0)
            release.set()
            await asyncio.wait_for(first, 1)
            with self.assertRaisesRegex(ValueError, "Player changed"):
                await asyncio.wait_for(duplicate, 1)
            # A natural exit can also change the player without an explicit
            # switch, before the next Core poll.
            async with self.core.media.lock:
                pending = asyncio.create_task(self.core.handle("media.play", data, True))
                await asyncio.sleep(0)
                movie.returncode = 0
            with self.assertRaisesRegex(ValueError, "Player changed"):
                await asyncio.wait_for(pending, 1)
            launch.assert_awaited_once()
            lookup.assert_called_once_with("mpv")
            self.assertEqual(self.core.handoff, handoff + 1)
            movie.terminate.assert_not_called()

    async def test_direct_controls_waiting_on_replacement(self):
        media = self.core.media
        for action, key, local in (("remote.media", "command", False),
                                   ("handset.press", "button", True)):
            for command in ("stop", "playpause", "forward", "rewind"):
                with self.subTest(action=action, command=command), patch.object(media, "control") as control:
                    media.player = Mock(returncode=None, wait=AsyncMock())
                    data = {key: command}
                    if not local:
                        data["mediaView"] = await self.phone_view()
                    async with media.lock:
                        choice = asyncio.create_task(self.core.handle(action, data, local))
                        await asyncio.sleep(0)
                        self.assertFalse(choice.done())
                        replacement = media.player = Mock(returncode=None, wait=AsyncMock())
                    error = (self.assertRaisesRegex(RuntimeError, "Player changed") if local
                             else self.assertRaises(web.HTTPConflict))
                    with error:
                        await asyncio.wait_for(choice, 1)
                    self.assertIs(media.player, replacement)
                    replacement.terminate.assert_not_called()
                    control.assert_not_awaited()

    async def test_quick_controls_waiting_on_replacement(self):
        media = self.core.media
        for label in ("Stop", "Play / pause", "−10 seconds", "+10 seconds"):
            with self.subTest(label=label), patch.object(media, "control") as control:
                media.player = Mock(returncode=None, wait=AsyncMock())
                self.core.handset.menu()
                async with media.lock:
                    choice = asyncio.create_task(self.menu_choice(label))
                    await asyncio.sleep(0)
                    self.assertFalse(choice.done())
                    self.assertIsNone(self.core.handset.menu_id)
                    replacement = media.player = Mock(returncode=None, wait=AsyncMock())
                await asyncio.wait_for(choice, 1)
                self.assertIs(media.player, replacement)
                replacement.terminate.assert_not_called()
                control.assert_not_awaited()

    async def test_quick_stop_stays_with_its_player(self):
        media = self.core.media
        browser = Mock(pid=4242, returncode=None, wait=AsyncMock())
        browser.terminate.side_effect = lambda: setattr(browser, "returncode", 0)
        media.apps.current = "spotify"
        media.apps.process = browser
        media.parked = True
        with patch("media.pause_spotify", side_effect=lambda pid: Mock(
                states=asyncio.StreamReader(), close=AsyncMock())), \
                patch("media.move_spotify"), patch("media.run") as control:
            await media.hold_music()
            movie = media.player = Mock(returncode=None, wait=AsyncMock())
            self.core.handset.menu()
            # Natural exit restores Spotify without closing Quick settings.
            movie.returncode = 0
            async with media.lock:
                await media.home(keep_music=True)
            self.core.publish_active()
            await self.menu_choice("Stop")
            browser.terminate.assert_not_called()
            self.assertEqual(media.spotify_pid, browser.pid)

            await media.hold_music()
            movie = media.player = Mock(returncode=None, wait=AsyncMock())
            self.core.handset.menu()
            await self.menu_choice("Stop")
            movie.terminate.assert_called_once_with()
            browser.terminate.assert_not_called()
            self.assertEqual(media.spotify_pid, browser.pid)
            self.core.handset.menu()
            await self.menu_choice("Close Spotify")
            browser.terminate.assert_called_once_with()
            self.assertEqual(media.spotify_pid, 0)
            control.assert_not_awaited()

    async def test_pointer_toggle_from_home_menu(self):
        with patch("handset.run", new_callable=AsyncMock, return_value="ok") as run:
            await self.core.handle("handset.press", {"button": "menu"}, True)
            await self.menu_choice("Toggle pointer")
            run.assert_awaited_once_with("hyprctl", "eval", "visusTogglePointer()")

    async def test_quick_smart_home_only_navigates(self):
        queue = asyncio.Queue()
        self.core.subscribers[queue] = True
        self.core.ha.handle = AsyncMock()
        await self.core.handle("input.key", {"key": "Menu"}, False)
        self.assertEqual(self.core.handset.buttons[:3], ["home", "settings", "smart"])
        self.assertNotIn("standby", self.core.handset.buttons)
        await self.menu_choice("Smart Home")
        events = []
        while not queue.empty():
            events.append(queue.get_nowait())
        self.assertIn({"event": "smart-home"}, events)
        self.core.ha.handle.assert_not_awaited()
        with self.assertRaises(ValueError):
            await self.core.handle("handset.press", {"button": "smart"}, True)

    async def test_handset_menu_is_not_a_generic_overlay_action(self):
        cec = self.core.hardware["cec"] = AsyncMock()
        cec.handle.return_value = {"available": True, "requested": "standby"}
        with self.assertRaises(web.HTTPForbidden):
            await self.core.handle("handset.press", {"button": "ok"}, False)
        with self.assertRaises(ValueError):
            await self.core.handle("handset.press", {"button": "confirm"}, True)
        await self.core.handle("input.key", {"key": "Menu"}, False)
        menu_id = self.core.handset.menu_id
        layers = (await self.core.snapshot())["layers"]
        self.assertEqual(layers["handset"][:2], ["home", "settings"])
        self.assertEqual(len(layers["handset"]), len(layers["overlay"]["components"][0]["items"]))
        with self.assertRaises(ValueError):
            await self.core.handle("overlay.update", dict(id=menu_id, revision=1, patch={"title": "fake"}), False)
        await self.menu_choice("TV controls…")
        self.assertEqual(self.core.handset.buttons[0], "menu")
        await self.menu_choice("Back to menu")
        cec.handle.assert_not_awaited()
        await self.menu_choice("TV controls…")
        event = await self.menu_choice("TV standby…")
        cec.handle.assert_not_awaited()
        with self.assertRaises(ValueError):
            await self.core.handle("overlay.event", event, True)
        await self.menu_choice("Cancel")
        cec.handle.assert_not_awaited()
        await self.core.handle("handset.press", {"button": "menu"}, True)
        await self.menu_choice("TV controls…")
        await self.menu_choice("TV standby…")
        await self.menu_choice("Put TV in standby")
        cec.handle.assert_awaited_once_with("standby", {})
        await self.core.handle("overlay.show", {"type": "ui", "focus": True, "components": [
            {"id": "buttons", "kind": "grid", "items": ["Put TV in standby"]}]}, False)
        self.assertNotIn("handset", (await self.core.snapshot())["layers"])
        await self.menu_choice("Put TV in standby")
        self.assertEqual(cec.handle.await_count, 1)

    async def test_native_field_stays_with_foreground(self):
        media = self.core.media
        media.apps.current = "spotify"
        media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
        for label in ("Next field", "Previous field"):
            with self.subTest(label=label), patch("handset.run", new_callable=AsyncMock) as send, \
                    patch("apps.Apps._status", return_value={}):
                media.parked = False
                self.core.handset.menu()
                async with media.lock:
                    home = asyncio.create_task(self.core.handle("app.home", {}, True))
                    await asyncio.sleep(0)
                    tab = asyncio.create_task(self.menu_choice(label))
                    await asyncio.sleep(0)
                    self.assertFalse(tab.done())
                await asyncio.wait_for(asyncio.gather(home, tab), 1)
                self.assertEqual(media.spotify_pid, 4242)
                send.assert_not_awaited()

    async def test_native_field_during_menu_change(self):
        media = self.core.media
        menu = self.core.handset
        media.apps.current = "joyn"
        for change in ("replacement", "focused"):
            with self.subTest(change=change), patch("handset.run", new_callable=AsyncMock) as send:
                media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
                menu.menu()
                async with media.lock:
                    tab = asyncio.create_task(self.menu_choice("Next field"))
                    await asyncio.sleep(0)
                    self.assertFalse(tab.done())
                    if change == "replacement":
                        media.apps.process = Mock(pid=4243, returncode=None, wait=AsyncMock())
                    menu.menu()
                    if change == "replacement":
                        menu.menu()  # No overlay, but the client has changed.
                await asyncio.wait_for(tab, 1)
                send.assert_not_awaited()

    async def test_web_menu_native_focus_never_submits(self):
        with patch("media.pause_spotify", return_value=None), patch("apps.executable", return_value="sh"), \
                patch("apps.asyncio.create_subprocess_exec",
                side_effect=self.fake_client), patch("handset.run", new_callable=AsyncMock) as run:
            for app in ("netflix", "prime", "disney", "joyn", "spotify", "youtube"):
                await self.core.handle("app.launch", {"id": app}, True)
                for label, args in [("Next field", ["-k", "Tab"]),
                                    ("Previous field", ["-M", "shift", "-k", "Tab", "-m", "shift"])]:
                    await self.core.handle("handset.press", {"button": "menu"}, True)
                    await self.menu_choice(label)
                    run.assert_awaited_once_with("wtype", "-s", "150", *args, "-s", "20")
                    run.reset_mock()
                await self.core.handle("handset.press", {"button": "menu"}, True)
                await self.menu_choice("TV controls…")
                await self.menu_choice("TV standby…")
                await self.menu_choice("Cancel")
            await self.core.handle("app.launch", {"id": "jellyfin"}, True)
            await self.core.handle("handset.press", {"button": "menu"}, True)
            self.assertNotIn("tab", self.core.handset.buttons)
            self.assertNotIn("smart", self.core.handset.buttons)

    async def test_text_input_uses_utf8_stdin(self):
        with patch("media.asyncio.create_subprocess_exec") as spawn:
            spawn.return_value.returncode = 0
            spawn.return_value.communicate.return_value = (b"", b"")
            await self.core.handle("input.text", {"text": "Grüße aus Wien"}, False)
            self.assertEqual(spawn.call_args.args, ("wtype", "-s", "65", "-"))
            self.assertEqual(spawn.call_args.kwargs["env"]["LC_ALL"], "C.UTF-8")
            spawn.return_value.communicate.assert_awaited_once_with("Grüße aus Wien".encode())

    async def test_no_generic_search_or_draft_dispatch(self):
        media = self.core.media
        menu = self.core.handset
        with patch("handset.input_event") as send, patch("media.run") as helper:
            for app in ("netflix", "joyn", "prime", "disney", "spotify", "youtube", "jellyfin"):
                media.apps.current = app
                media.apps.process = Mock(pid=4242, returncode=None, wait=AsyncMock())
                await self.core.handle("input.key", {"key": "Menu"}, False)
                self.assertNotIn("keyboard", menu.buttons)
                self.assertNotIn("type", menu.buttons)
                self.assertIn("playpause", menu.buttons)
                self.assertEqual("tab" in menu.buttons, app != "jellyfin")
                data = {"id": menu.menu_id, "revision": 1, "text": "Fixture"}
                for local, error in ((True, ValueError), (False, web.HTTPForbidden)):
                    with self.assertRaises(error):
                        await self.core.handle("handset.type", data, local)
                await self.core.handle("handset.press", {"button": "menu"}, True)
                with self.assertRaises(ValueError):
                    await self.core.handle("handset.type", data, True)
            send.assert_not_awaited()
            helper.assert_not_awaited()

    async def test_retired_action_rejected_by_tv_socket(self):
        sock = str(self.root / "control.sock")
        await web.UnixSite(await self.runner(True), sock).start()
        async with aiohttp.ClientSession("http://localhost", connector=aiohttp.UnixConnector(path=sock)) as tv:
            with patch("handset.input_event") as send, patch("media.run") as helper:
                response = await tv.post("/api/v1/action", json={
                    "action": "handset.type", "data": {"id": "obsolete", "revision": 1, "text": "Fixture"}})
                self.assertEqual(response.status, 400)
                self.assertNotIn("Fixture", await response.text())
                send.assert_not_awaited()
                helper.assert_not_awaited()

    async def test_handset_volume_target(self):
        cec = self.core.hardware["cec"] = AsyncMock()
        cec.handle.return_value = {"available": False}
        async def change(label):
            await self.core.handle("handset.press", {"button": "menu"}, True)
            await self.menu_choice(label)
        await change("Volume keys: Visus")
        self.assertFalse(self.core.handset.tv_volume)
        with patch("server.run", new_callable=AsyncMock, return_value="Volume: 0.30") as run:
            await self.core.handle("handset.press", {"button": "up"}, True)
            self.assertEqual(run.await_count, 2)
            cec.handle.return_value = {"available": True, "requested": "status"}
            await change("Volume keys: Visus")
            self.assertTrue(Core(self.root, self.root).handset.tv_volume)
            cec.handle.return_value = {"available": False}
            await self.core.handle("handset.press", {"button": "down"}, True)
            cec.handle.assert_awaited_with("quieter", {})
            self.assertEqual(run.await_count, 2)
            await change("Volume keys: TV")
            self.assertFalse(self.core.handset.tv_volume)

    spawn = staticmethod(asyncio.create_subprocess_exec)

    async def fake_client(self, *args, **kwargs):
        return await self.spawn("sleep", "30")

    def test_local_files(self):
        files = self.root / "Videos"
        files.mkdir()
        (files / "clip.mp4").touch()
        (files / "link.mp4").symlink_to(files / "clip.mp4")
        self.assertEqual(resolve_file("Videos", "clip.mp4"), files / "clip.mp4")
        for name in ("../clip.mp4", "link.mp4", ".hidden.mp4", "https://example.test/a.mp4"):
            with self.assertRaises(ValueError):
                resolve_file("Videos", name)
