"""Home Assistant bridge for Visus Core. The router must keep configure local."""

import asyncio
import json
import math
import os
import re
import tempfile
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp


async def reject_redirect(*_):
    # ws_connect follows redirects by default. Never send the auth frame elsewhere.
    raise ValueError("Unexpected redirect")


def credentials(url, token):
    if not isinstance(url, str) or not re.fullmatch(r"https://[a-zA-Z0-9.\[\]:-]+/?", url):
        raise ValueError
    parsed = urlsplit(url)
    if not parsed.hostname or parsed.port == 0 or parsed.netloc.endswith(":"):
        raise ValueError
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~-]{1,4096}", token):
        raise ValueError
    return url.rstrip("/"), token


def commands(domain, attrs):
    """Map UI verbs to a fixed service and parameters, not arbitrary service calls."""
    if domain in ("light", "switch"):
        return {"Toggle": ("toggle", {})}
    if domain in ("script", "scene"):
        return {"Run": ("turn_on", {})}
    result = {}
    features = attrs.get("supported_features") or 0
    if domain == "media_player":
        for bit, label, service in (
            (16384, "Play", "media_play"),
            (1, "Pause", "media_pause"),
            (16, "Previous", "media_previous_track"),
            (32, "Next", "media_next_track"),
            (1024, "Volume −", "volume_down"),
            (1024, "Volume +", "volume_up"),
            (128, "Power on", "turn_on"),
            (256, "Power off", "turn_off"),
        ):
            if features & bit:
                result[label] = (service, {})
    if domain == "climate":
        target = attrs.get("temperature")
        if features & 1 and isinstance(target, (int, float)):
            step = attrs.get("target_temp_step") or 1
            for label, amount in (("Cooler", -step), ("Warmer", step)):
                value = round(target + amount, 2)
                if math.isfinite(value) and attrs.get("min_temp", -math.inf) <= value <= attrs.get(
                    "max_temp", math.inf
                ):
                    result[label] = ("set_temperature", {"temperature": value})
        for mode in attrs.get("hvac_modes", []):
            if mode in ("off", "heat", "cool", "heat_cool", "auto", "dry", "fan_only"):
                result[mode.title()] = ("set_hvac_mode", {"hvac_mode": mode})
    return result


class HomeAssistant:
    def __init__(self):
        self.path = Path.home() / ".config/visus/homeassistant.json"
        self.url = self.token = ""
        self.favorites = set()
        self.message = "Not configured"
        self.connected = False
        self.entities = {}
        self.rooms = {}
        self.hidden = set()
        self.task = self.session = None
        self.lock = asyncio.Lock()

    async def start(self):
        trace = aiohttp.TraceConfig()
        trace.on_request_redirect.append(reject_redirect)
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=10),
            trace_configs=[trace],
            cookie_jar=aiohttp.DummyCookieJar(),
        )
        try:
            if self.path.stat().st_mode & 0o077:
                raise ValueError
            config = json.loads(self.path.read_text())
            favorites = set(config["favorites"])
            if not all(isinstance(key, str) for key in favorites):
                raise ValueError
            self.url, self.token = credentials(config["url"], config["token"])
            self.favorites = favorites
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError, KeyError):
            self.message = "Check Home Assistant settings and file permissions"
            return
        self.task = asyncio.create_task(self._run())

    async def _stop(self):
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None
        self.connected = False
        self.entities.clear()
        self.rooms.clear()
        self.hidden.clear()

    async def close(self):
        await self._stop()
        if self.session:
            await self.session.close()

    def _save(self, url, token, favorites):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent, delete=False) as file:
            try:
                json.dump(dict(url=url, token=token, favorites=sorted(favorites)), file)
                file.close()
                os.replace(file.name, self.path)
            finally:
                Path(file.name).unlink(missing_ok=True)

    async def _run(self):
        delay = 1
        while True:
            try:
                self.message = "Connecting…"
                async with self.session.ws_connect(
                    "wss" + self.url[5:] + "/api/websocket", heartbeat=30, max_msg_size=16777216
                ) as ws:
                    async with asyncio.timeout(30):
                        await self._initialize(ws)
                    self.connected = True
                    self.message = "Connected"
                    delay = 1
                    while True:
                        self._event(await ws.receive_json())
            except PermissionError:
                self.message = "Authentication failed. Replace the token in Settings."
                return
            except (aiohttp.ClientError, OSError, ValueError, TypeError, KeyError, AttributeError):
                self.message = "Offline · reconnecting"
            finally:
                self.connected = False
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _initialize(self, ws):
        if (await ws.receive_json())["type"] != "auth_required":
            raise ValueError
        await ws.send_json({"type": "auth", "access_token": self.token})
        if (await ws.receive_json())["type"] != "auth_ok":
            raise PermissionError

        async def request(number, kind, **params):
            await ws.send_json(dict(id=number, type=kind, **params))
            while True:
                reply = await ws.receive_json()
                if reply.get("type") == "event":
                    self._event(reply)
                    continue
                if reply.get("id") != number or reply.get("type") != "result":
                    raise ValueError
                if not reply.get("success"):
                    if kind.startswith("config/"):
                        return []  # Restricted HA users may not see registry metadata.
                    raise ValueError
                return reply.get("result")

        areas = {r["area_id"]: r["name"] for r in await request(1, "config/area_registry/list")}
        devices = {
            r["id"]: r.get("area_id") for r in await request(2, "config/device_registry/list")
        }
        registry = await request(3, "config/entity_registry/list")
        self.hidden = {
            r["entity_id"] for r in registry if r.get("hidden_by") or r.get("disabled_by")
        }
        self.rooms = {
            r["entity_id"]: areas.get(r.get("area_id") or devices.get(r.get("device_id")), "Other")
            for r in registry
        }
        await request(4, "subscribe_events", event_type="state_changed")
        states = await request(5, "get_states")
        self.entities.clear()
        for entry in states:
            self._update(entry["entity_id"], entry)

    def _event(self, message):
        if message.get("type") == "event" and message.get("id") == 4:
            data = message["event"]["data"]
            self._update(data["entity_id"], data.get("new_state"))

    def _update(self, key, entry):
        self.entities.pop(key, None)
        if (
            not entry
            or key in self.hidden
            or not re.fullmatch(
                r"(light|switch|climate|scene|script|sensor|media_player)\.[a-z0-9_]+", key
            )
        ):
            return
        domain = key.split(".")[0]
        attrs = entry.get("attributes", {})
        if domain == "sensor" and attrs.get("device_class") not in ("temperature", "humidity"):
            return
        state = entry["state"]
        available = state != "unavailable" and (state != "unknown" or domain == "scene")
        if domain == "sensor" and available:
            state += " " + (attrs.get("unit_of_measurement") or "")
        if domain == "climate" and available:
            if attrs.get("current_temperature") is not None:
                state += f" · {attrs['current_temperature']}°"
            if attrs.get("temperature") is not None:
                state += f" → {attrs['temperature']}°"
        try:
            actions = commands(domain, attrs) if available else {}
        except (TypeError, ValueError, OverflowError):
            # An integration with incomplete capabilities must not break all rooms.
            actions = {}
        self.entities[key] = dict(
            entity_id=key,
            name=attrs.get("friendly_name") or key,
            room=self.rooms.get(key, "Other"),
            state=state,
            available=available,
            actions=actions,
        )

    def status(self):
        items = [
            dict(
                row,
                favorite=key in self.favorites,
                available=self.connected and row["available"],
                actions=list(row["actions"]) if self.connected else [],
            )
            for key, row in self.entities.items()
        ]
        items.sort(key=lambda row: (row["room"], row["name"], row["entity_id"]))
        return dict(url=self.url, connected=self.connected, message=self.message, entities=items)

    async def handle(self, action: str, data: dict) -> dict:
        if action == "status":
            return self.status()
        async with self.lock:
            try:
                if action == "configure":
                    if data.get("forget") is True:
                        self.path.unlink(missing_ok=True)
                        await self._stop()
                        self.url = self.token = ""
                        self.favorites.clear()
                        self.message = "Not configured"
                    else:
                        url, token = credentials(data.get("url"), data.get("token"))
                        favorites = self.favorites if self.url == url else set()
                        self._save(url, token, favorites)
                        await self._stop()
                        self.url, self.token, self.favorites = url, token, favorites
                        self.message = "Connecting…"
                        self.task = asyncio.create_task(self._run())
                elif action in ("favorite", "control"):
                    key = data.get("entity_id")
                    if not isinstance(key, str) or key not in self.entities:
                        return {"error": "Entity not found"}
                    if action == "favorite":
                        favorites = self.favorites ^ {key}
                        self._save(self.url, self.token, favorites)
                        self.favorites = favorites
                    else:
                        verb = data.get("command")
                        actions = self.entities[key]["actions"]
                        if not self.connected or not isinstance(verb, str) or verb not in actions:
                            return {"error": "Action unavailable"}
                        service, params = actions[verb]
                        domain = key.split(".")[0]
                        async with self.session.post(
                            f"{self.url}/api/services/{domain}/{service}",
                            allow_redirects=False,
                            headers={"Authorization": f"Bearer {self.token}"},
                            json=dict(entity_id=key, **params),
                        ) as response:
                            if response.status != 200:
                                return {"error": "Home Assistant refused the command"}
                else:
                    return {"error": "Unknown Home Assistant action"}
            except (aiohttp.ClientError, OSError, ValueError):
                return {
                    "error": "Check HTTPS address and token"
                    if action == "configure"
                    else "Home Assistant request failed"
                }
            return self.status()
