import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "visus/core"))
try:
    from homeassistant_visus import HomeAssistant, reject_redirect
except ModuleNotFoundError as exc:
    if exc.name != "aiohttp":
        raise
    raise unittest.SkipTest("Visus HA tests require aiohttp") from exc


def entity(key, state="off", **attrs):
    return dict(entity_id=key, state=state, attributes=attrs)


def event(key, state):
    return dict(type="event", id=4, event=dict(data=dict(entity_id=key, new_state=state)))


class HomeAssistantTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.ha = HomeAssistant()
        self.ha.path = Path(directory.name) / "visus/homeassistant.json"
        self.session = MagicMock()
        self.session.close = AsyncMock()
        self.session.post.return_value.__aenter__.return_value.status = 200
        factory = patch("homeassistant_visus.aiohttp.ClientSession", return_value=self.session)
        factory.start()
        self.addCleanup(factory.stop)
        await self.ha.start()
        self.addAsyncCleanup(self.ha.close)
        self.settings = {"url": "https://ha.example.test:8123/", "token": "mock.test.only"}

    async def test_security_and_forget(self):
        for url in (
            "http://host",
            "https://user@host",
            "https://host/path",
            "https://host?key",
            "https://host:99999",
        ):
            reply = await self.ha.handle("configure", dict(self.settings, url=url))
            self.assertIn("error", reply)
        self.assertIn(
            "error", await self.ha.handle("configure", dict(self.settings, token="token\r\n"))
        )
        self.session.ws_connect.assert_not_called()
        with self.assertRaises(ValueError):
            await reject_redirect()
        reply = await self.ha.handle("configure", self.settings)
        self.assertNotIn(self.settings["token"], json.dumps(reply))
        self.assertEqual(self.ha.path.stat().st_mode & 0o777, 0o600)
        # Never reuse the stored credential on a different server.
        self.assertIn("error", await self.ha.handle("configure", {"url": "https://other"}))
        await self.ha.handle("configure", {"forget": True})
        self.assertFalse(self.ha.path.exists())
        self.assertFalse(self.ha.token)

    async def test_state_stream_and_room_assignment(self):
        ws = self.session.ws_connect.return_value.__aenter__.return_value
        queue = asyncio.Queue()
        ws.receive_json = AsyncMock(side_effect=queue.get)
        queue.put_nowait({"type": "auth_required"})
        queue.put_nowait({"type": "auth_ok"})
        for i, data in enumerate(
            (
                [{"name": "Hall", "area_id": "h"}, {"name": "Office", "area_id": "o"}],
                [{"id": "d", "area_id": "o"}],
                [
                    {"entity_id": "light.lamp", "device_id": "d"},
                    {"entity_id": "switch.plug", "device_id": "d", "area_id": "h"},
                ],
                None,
                [
                    entity("light.lamp"),
                    entity("switch.plug"),
                    entity("lock.door"),
                    entity("sensor.secret"),
                    entity(
                        "sensor.room", "19", device_class="temperature", unit_of_measurement="°C"
                    ),
                    entity("sensor.air", "50", device_class="humidity", unit_of_measurement="%"),
                ],
            ),
            1,
        ):
            queue.put_nowait(dict(type="result", id=i, success=True, result=data))
        queue.put_nowait(event("light.lamp", entity("light.lamp", "on")))
        await self.ha.handle("configure", self.settings)
        async with asyncio.timeout(1):
            while not queue.empty():
                await asyncio.sleep(0)
        self.assertEqual(
            self.session.ws_connect.call_args.args[0], "wss://ha.example.test:8123/api/websocket"
        )
        self.assertEqual(
            ws.send_json.call_args_list[0].args[0]["access_token"], self.settings["token"]
        )
        self.assertEqual(ws.send_json.call_args_list[4].args[0]["event_type"], "state_changed")
        status = await self.ha.handle("status", {})
        self.assertTrue(status["connected"])
        rows = {r["entity_id"]: r for r in status["entities"]}
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows["light.lamp"]["room"], "Office")
        self.assertEqual(rows["light.lamp"]["state"], "on")
        self.assertEqual(rows["switch.plug"]["room"], "Hall")
        self.assertEqual(rows["sensor.room"]["state"], "19 °C")
        self.assertEqual(rows["sensor.air"]["state"], "50 %")
        self.assertFalse(rows["sensor.room"]["actions"])
        self.ha._event(event("switch.plug", None))
        self.assertNotIn("switch.plug", self.ha.entities)

    async def test_controls_and_favorites(self):
        await self.ha.handle("configure", self.settings)
        await self.ha._stop()
        self.ha.connected = True
        for row, command, service in (
            (entity("switch.plug"), "Toggle", "switch/toggle"),
            (entity("scene.dinner", "unknown"), "Run", "scene/turn_on"),
            (entity("script.sleep"), "Run", "script/turn_on"),
            (entity("media_player.tv", supported_features=1), "Pause", "media_player/media_pause"),
            (
                entity(
                    "climate.unit",
                    supported_features=1,
                    temperature=21,
                    target_temp_step=0.5,
                    max_temp=21,
                ),
                "Cooler",
                "climate/set_temperature",
            ),
        ):
            key = row["entity_id"]
            self.ha._update(key, row)
            result = await self.ha.handle(
                "control", dict(entity_id=key, command=command, extra="ignored")
            )
            self.assertNotIn("error", result)
            call = self.session.post.call_args
            self.assertTrue(call.args[0].endswith("/api/services/" + service))
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertNotIn("extra", call.kwargs["json"])
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer mock.test.only")
        self.assertEqual(call.kwargs["json"]["temperature"], 20.5)
        self.assertNotIn("Warmer", self.ha.entities["climate.unit"]["actions"])
        await self.ha.handle("favorite", {"entity_id": "switch.plug"})
        await self.ha.close()
        self.ha.favorites.clear()
        await self.ha.start()
        self.assertEqual(self.ha.favorites, {"switch.plug"})

    async def test_disconnect_and_invalid_commands(self):
        self.ha._update("light.lamp", entity("light.lamp"))
        payload = dict(entity_id="light.lamp", command="Toggle")
        self.assertIn("error", await self.ha.handle("control", payload))
        self.assertFalse(self.ha.status()["entities"][0]["actions"])
        self.ha.connected = True
        self.assertIn(
            "error", await self.ha.handle("control", dict(payload, command="lock/unlock"))
        )
        self.ha._update("light.lamp", entity("light.lamp", "unavailable"))
        self.assertIn("error", await self.ha.handle("control", payload))
        self.session.post.assert_not_called()

    async def test_reconnect_then_stop_on_bad_token(self):
        ws = self.session.ws_connect.return_value.__aenter__.return_value
        ws.receive_json = AsyncMock(
            side_effect=[OSError(), {"type": "auth_required"}, {"type": "auth_invalid"}]
        )
        with patch("homeassistant_visus.asyncio.sleep", new_callable=AsyncMock) as sleep:
            await self.ha.handle("configure", self.settings)
            await asyncio.wait_for(self.ha.task, timeout=1)
            sleep.assert_awaited_once_with(1)
        self.assertFalse(self.ha.connected)
        self.assertIn("Authentication failed", self.ha.message)
