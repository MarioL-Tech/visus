"""Owner-only Unix API and opt-in private HTTPS transport."""
import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import struct
import time

from aiohttp import web

from apps import ClientNotInstalled
from mpris import PlaybackError


def save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        os.chmod(tmp, 0o600)
        json.dump(data, stream)
    tmp.replace(path)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def device_id(key):
    # Stable label for an existing browser pairing, not its stored digest.
    label = digest("visus-device:" + key).upper()
    return "-".join(label[i:i + 4] for i in (0, 4, 8))


SECOND_NS = 1_000_000_000


class ClockUnavailable(OSError):
    pass


def boot_ns():
    try:
        now = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    except (AttributeError, OSError, ValueError) as error:
        raise ClockUnavailable from error
    if type(now) is not int or now < 0:
        raise ClockUnavailable
    return now


def before(deadline, until_ns):
    # Keep the original loop cap, but count suspend as well. Never compare
    # timestamps across clocks or derive a new budget on wake.
    now = asyncio.get_running_loop().time()
    return boot_ns() < until_ns and now < deadline


class AssistantInvite:
    """One outstanding link OR presentation grant, never a paired remote."""

    def __init__(self, pairing):
        self.pairing = pairing
        self.cancel()

    def cancel(self):
        self.key = ""
        self.deadline = 0
        self.until_ns = 0
        self.target = None
        self.link = False

    def active(self):
        # Idle checks also need a clock. A failed sample is neither a live
        # credential nor evidence that a new session may start.
        try:
            return before(self.deadline, self.until_ns)
        except ClockUnavailable:
            self.cancel()
            raise

    def issue(self, *, link=False, selection=None):
        self.cancel()
        now = asyncio.get_running_loop().time()
        boot = boot_ns()
        seconds = 90
        if selection:
            seconds = min(seconds, int(selection.timer.when() - now),
                          (selection.until_ns - boot) // SECOND_NS)
        if seconds < 1:
            return None
        token = secrets.token_urlsafe(32)
        self.link = link
        self.key = digest(token)
        self.deadline = now + seconds
        self.until_ns = boot + seconds * SECOND_NS
        self.target = (self.pairing.origin, self.pairing.generation)
        if link:
            result = {"link": token, "expiresIn": 90, "origin": self.pairing.origin}
        else:
            result = {"token": token, "expiresIn": seconds, "origin": self.pairing.origin,
                      "audience": sorted(device_id(key) for key in self.pairing.devices)}
        if not self.active():
            self.cancel()
            return None
        return result

    def check(self, key, *, link=False):
        if (link != self.link or not self.key or not hmac.compare_digest(self.key, key)
                or self.target != (self.pairing.origin, self.pairing.generation)):
            raise web.HTTPUnauthorized()
        try:
            if not self.active():
                raise web.HTTPUnauthorized()
        except ClockUnavailable:
            raise web.HTTPUnauthorized() from None


class FilmSession:
    """One owner-local or invited connection, one mood and at most one row."""

    def __init__(self, core):
        self.core = core
        self.ws = web.WebSocketResponse(heartbeat=10, timeout=1, max_msg_size=64)
        self.id = ""
        self.chosen = False
        self.invited = False
        self.timer = None
        self.until_ns = 0

    def limit(self, seconds):
        self.arm(asyncio.get_running_loop().time() + seconds, boot_ns() + seconds * SECOND_NS)

    def arm(self, deadline, until_ns):
        if self.timer:
            self.timer.cancel()
        self.until_ns = until_ns
        self.timer = asyncio.get_running_loop().call_at(deadline, self.current)

    def expire(self):
        if self.core.films is not self or not self.timer:
            return
        try:
            if not before(self.timer.when(), self.until_ns) or (self.invited and not self.core.assistant.key):
                self.finish()
        except ClockUnavailable:
            self.finish()
            raise

    def current(self):
        # Housekeeping and projections must keep working on clock failure.
        # Admission uses expire() directly so the failing attempt is refused.
        try:
            self.expire()
        except ClockUnavailable:
            return False
        return self.core.films is self

    def advance(self, seconds):
        # Keep the old cutoff through setup of the next stage. A timer
        # callback alone cannot veto a handoff queued across suspend.
        previous = (self.timer.when(), self.until_ns) if self.timer else None
        try:
            self.limit(seconds)
            if self.current() and (not previous or before(*previous)):
                return True
        except ClockUnavailable:
            pass
        self.finish()
        return False

    def finish(self, *, quiet=False):
        if self.core.films is not self:
            return
        if self.timer:
            self.timer.cancel()
        self.core.films = None
        if self.chosen:
            self.core.invalidate_phone_media()
        self.core.assistant.cancel()
        # Presentation only. Never put an owner decision or reason on the TV.
        self.core.emit("films", private=True, filmOffer="", filmQuiet=quiet)
        # During prepare() the writer may not be ready to close yet.
        if self.id and self.ws.prepared and not self.ws.closed:
            asyncio.create_task(self.ws.close())

    async def choose(self, data):
        if set(data) != {"id", "mood"} or type(data["mood"]) is not int or data["mood"] not in range(4):
            raise ValueError("Choose a film mood")
        if self.chosen or self.ws.closed or self.core.film_busy():
            raise web.HTTPConflict()
        # A queued key can run before an already due expiry callback.
        # Never replace an expired offer with a fresh review deadline.
        if not self.current():
            raise web.HTTPConflict()
        self.chosen = True
        self.core.invalidate_phone_media()
        if not self.advance(210):  # owner decision, inference and review
            raise web.HTTPConflict()
        await self.ws.send_json({"mood": data["mood"]})
        self.current()

    async def serve(self, request, *, linked=False):
        core = self.core
        if core.films:
            core.films.expire()
        if core.films or not core.pairing.origin:
            raise web.HTTPConflict()
        if linked:
            core.assistant.check(request["key"], link=True)
            if not self.ws.can_prepare(request).ok:
                raise web.HTTPBadRequest()
            core.assistant.check(request["key"], link=True)
            # Consume the ticket, but keep its original bounds through upgrade.
            self.arm(core.assistant.deadline, core.assistant.until_ns)
        elif core.assistant.active():
            raise web.HTTPConflict()
        # Consume and reserve before the first await. A failed upgrade after
        # this point requires a fresh link, never a replay.
        core.assistant.cancel()
        core.films = self
        try:
            await self.ws.prepare(request)
            if not self.current():
                await self.ws.close()
                return self.ws
            self.id = secrets.token_hex(16)
            if self.ws.closed or not self.advance(90):
                return self.ws
            core.emit("films", private=True, filmOffer=self.id)
            async for message in self.ws:
                if (core.films is not self or not self.chosen or self.invited or message.data != "invite"
                        or core.assistant.key or self.ws.closed or core.film_busy() or not self.current()):
                    break
                # Losing a grant (including on clock failure) cannot reopen
                # the one invitation on this connection.
                self.invited = True
                # Never extend the selection deadline for a late invitation.
                try:
                    grant = core.assistant.issue(selection=self)
                except ClockUnavailable:
                    break
                if not grant:
                    break
                self.arm(core.assistant.deadline, core.assistant.until_ns)
                if not self.current():
                    break
                await self.ws.send_json(grant)
                if not self.current():
                    break
        finally:
            self.finish()
        return self.ws


class Pairing:
    def __init__(self, path):
        self.generation = 0
        self.path = path
        self.devices = json.loads(path.read_text()) if path.exists() else {}
        self.code = ""
        self.expiry = 0
        self.origin = ""

    def issue(self):
        if not self.origin:
            raise ValueError("Remote HTTPS not configured")
        self.code = secrets.token_urlsafe(32)
        self.expiry = time.monotonic() + 90
        return self.origin + "/#pair=" + self.code

    def redeem(self, value):
        if not (isinstance(value, str) and value.isascii() and self.code
                and time.monotonic() < self.expiry and hmac.compare_digest(self.code, value)):
            raise web.HTTPUnauthorized()
        self.code = ""
        secret = secrets.token_urlsafe(32)
        devices = {**self.devices, digest(secret): time.strftime("%Y-%m-%d %H:%M")}
        save(self.path, devices)
        self.devices = devices
        self.generation += 1
        return secret

    def revoke_one(self, data):
        if set(data) != {"id"}:
            raise ValueError("Select one pairing")
        matches = [key for key in self.devices if device_id(key) == data["id"]]
        if len(matches) != 1:
            raise ValueError("Pairing missing or ambiguous")
        remaining = self.devices.copy()
        del remaining[matches[0]]
        save(self.path, remaining)
        self.devices = remaining
        self.generation += 1
        self.code = ""
        return matches[0]

    async def local(self, action):
        if action in ("pair", "check"):
            if not self.origin:
                raise ValueError("Remote HTTPS not configured")
            url = self.issue() if action == "pair" else self.origin + "/connection-check"
            issued = self.code if action == "pair" else None
            try:
                proc = await asyncio.create_subprocess_exec(
                    "qrencode", "-t", "PNG", "-o", "-", "-s", "8",
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
                png, _ = await proc.communicate(url.encode())
                if proc.returncode or not png:
                    raise RuntimeError("QR unavailable")
                if issued and (self.code != issued or time.monotonic() >= self.expiry):
                    raise RuntimeError("Pairing code no longer active")
                image = "data:image/png;base64," + base64.b64encode(png).decode()
            except BaseException:
                # Cancellation also abandons this code, never a later request.
                if issued and self.code == issued:
                    self.code = ""
                raise
            return {"image": image, "check": action == "check"}
        if action == "revoke":
            save(self.path, {})
            self.devices.clear()
            self.generation += 1
        if action in ("cancel", "revoke"):
            self.code = ""
        elif action != "status":
            raise ValueError("Unknown pairing request")
        return {"origin": self.origin, "count": len(self.devices),
                "devices": [{"id": device_id(key), "paired": date} for key, date in self.devices.items()],
                "remaining": max(0, int(self.expiry - time.monotonic())) if self.code else 0}


def tls_config(path):
    cfg = json.loads(path.read_text())
    address = ipaddress.IPv4Address(cfg["address"])
    networks = ("10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12", "100.64.0.0/10")
    if not any(address in ipaddress.ip_network(n) for n in networks):
        raise ValueError("A private IPv4 address is required")
    host = cfg["hostname"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}", host):
        raise ValueError("Invalid host")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cfg["cert"], cfg["key"])
    return str(address), "https://" + host + ":8789", context


def same_user(request):
    sock = request.transport.get_extra_info("socket")
    if sock.family != socket.AF_UNIX:
        return False
    cred = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    return struct.unpack("3i", cred)[1] == os.getuid()


def overlay_event(overlays, message, *, watch):
    """Revalidate queued Picks immediately before writing. Never substitute a successor."""
    layers = message.get("layers")
    queued = layers and layers.get("overlay")
    retired = message.get("_retired_picks")
    if not retired and not (queued and queued["type"] == "picks"):
        return message

    # Subscribers can share nested objects with each other and the POST response.
    event = message.copy()
    event.pop("_retired_picks", None)
    event["layers"] = layers.copy()
    if queued:
        ref = {"id": queued["id"], "revision": queued["revision"]}
        current = overlays.handle("status", {})["overlay"]
        if current and (current["id"], current["revision"]) == (ref["id"], ref["revision"]):
            if watch:
                event["layers"]["picksUntilBootMs"] = overlays.picks_until_ns // 1_000_000
        else:
            current = None
            retired = ref
        event["layers"]["overlay"] = current
    if watch and retired:
        event["layers"]["retiredPicks"] = retired
    return event


def application(core, assets, local=False):
    pairing = core.pairing

    @web.middleware
    async def guard(request, handler):
        if local:
            if not same_user(request):
                raise web.HTTPForbidden()
        else:
            if not pairing.origin or "https://" + request.host != pairing.origin:
                raise web.HTTPForbidden()
            if request.headers.get("Origin", pairing.origin) != pairing.origin:
                raise web.HTTPForbidden()
            if request.path.startswith("/api/") and request.path != "/api/v1/pair":
                auth = request.headers.get("Authorization", "")
                key = digest(auth[7:])
                if not auth.startswith("Bearer "):
                    raise web.HTTPUnauthorized()
                if request.match_info.handler is film_link:
                    if not request.secure or "Origin" in request.headers or request.query_string:
                        raise web.HTTPForbidden()
                    core.assistant.check(key, link=True)
                elif request.match_info.handler is assistant_picks:
                    core.assistant.check(key)
                elif key not in pairing.devices:
                    raise web.HTTPUnauthorized()
                request["key"] = key
        try:
            return await handler(request)
        except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError):
            return web.json_response({"error": "Unsupported or invalid request"}, status=400)
        except PlaybackError as error:
            return web.json_response({"error": str(error)}, status=503)
        except (OSError, RuntimeError, asyncio.TimeoutError):
            return web.json_response({"error": "Operation failed or unavailable"}, status=503)

    async def headers(request, response):
        response.headers.update({
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; "
                                       "base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        })

    async def body(request):
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        obj = await request.json()
        if not isinstance(obj, dict):
            raise ValueError()
        return obj

    async def film_broker(request):
        return await FilmSession(core).serve(request)

    async def film_link(request):
        return await FilmSession(core).serve(request, linked=True)

    async def assistant_picks(request):
        data = await body(request)
        # A grant can expire, be replaced or be used while reading the body.
        core.assistant.check(request["key"])
        core.present_picks(data)
        return web.Response(status=204)

    async def pair(request):
        token = pairing.redeem((await body(request))["code"])
        if core.films:
            core.films.finish()
        return web.json_response({"token": token})

    async def share(request):
        key = request["key"]
        receiver = core.photos
        kind = request.match_info["kind"]
        operation = request.match_info["operation"]
        if receiver.kind != kind:
            raise web.HTTPConflict() if operation == "offer" else web.HTTPGone()
        if operation == "chunk":
            identifier = request.headers.get("X-Visus-" + kind.title())
            receiver.check(key, identifier)
            if receiver.phase != "receiving" and not (kind == "screen" and receiver.phase == "live"):
                raise web.HTTPConflict()
            if request.content_type != "application/octet-stream" or request.headers.get("Content-Encoding"):
                raise web.HTTPUnsupportedMediaType()
            offset = int(request.headers["X-Visus-Offset"])
            async with asyncio.timeout(8):
                block = await request.read()
            if key not in pairing.devices:
                raise web.HTTPUnauthorized()
            if kind == "video":
                return web.json_response(await receiver.stream(key, identifier, offset, block))
            return web.json_response(receiver.append(key, identifier, offset, block))
        # Offers have no transfer ID yet. Bind the read to the TV's
        # waiting session, even if it reopens the same kind of receiver.
        session_id = receiver.id
        data = await body(request)
        if key not in pairing.devices:
            raise web.HTTPUnauthorized()
        if operation == "offer":
            if receiver.kind != kind or receiver.id != session_id:
                raise web.HTTPConflict()
            return web.json_response(receiver.offer(key, request.remote, data))
        result = receiver.check(key, data["id"])
        if operation == "cancel":
            receiver.close()
            return web.json_response({})
        return web.json_response(result)

    def phone_fields(result):
        # App status also accompanies launch, stop and Home. HA state
        # accompanies controls and events. Keep setup fields on the TV
        # without modifying the shared snapshot or the pairing response.
        if isinstance(result, dict):
            return {k: v for k, v in result.items() if k not in ("server", "url", "token")}
        return result

    async def action(request):
        obj = await body(request)
        name, data = obj["action"], obj.get("data", {})
        if not isinstance(name, str) or not isinstance(data, dict):
            raise ValueError()
        if not local and request["key"] not in pairing.devices:
            raise web.HTTPUnauthorized()
        async with asyncio.timeout(40):
            try:
                result = await core.handle(name, data, local)
            except ClientNotInstalled:
                if name != "app.launch" or set(data) != {"id"}:
                    raise
                return web.json_response({"error": "App not installed. Check Settings → Applications."}, status=400)
        if not local:
            result = phone_fields(result)
        if not local and name == "remote.state":
            result["deviceId"] = device_id(request["key"])
        return web.json_response(result)

    async def events(request):
        ws = request.path.endswith("/events")
        response = web.WebSocketResponse(max_msg_size=1024, heartbeat=20) if ws else web.StreamResponse()
        await response.prepare(request)
        # aiohttp processes control frames only while receiving. Data frames
        # from a subscriber are not commands; all actions use authenticated POST.
        async def receive():
            async for _ in response:
                await response.close(code=1008, message=b"Read only")
        reader = asyncio.create_task(receive()) if ws else None
        queue = asyncio.Queue(64)
        core.subscribers[queue] = local
        try:
            if local:
                await queue.put(await core.snapshot())
            while (not reader or not reader.done()) and (local or request["key"] in pairing.devices):
                try:
                    event = await asyncio.wait_for(queue.get(), 5)
                except asyncio.TimeoutError:
                    event = {"event": "heartbeat"}
                if not local and request["key"] not in pairing.devices:
                    break
                if not local and event["event"] == "ha":
                    event = {**event, "state": phone_fields(event["state"])}
                # The private receiver may have closed or replaced its file
                # while this event waited. Keep initial snapshots complete,
                # but never replay old prompts, senders or image paths.
                if local and "photo" in event:
                    core.photos.expire()
                    current_photo = core.photos.snapshot()
                    if event["event"] == "snapshot":
                        event = {**event, "photo": current_photo}
                    elif event["photo"] != current_photo:
                        continue
                event = overlay_event(core.overlays, event, watch=local and not ws)
                # Refresh a full initial snapshot, but never apply a queued
                # delta (including a quiet clear) to a replacement session.
                if local and event["event"] == "snapshot":
                    event = {**event, "filmOffer": core.film_offer()}
                elif local and event["event"] == "films":
                    if event["filmOffer"] != core.film_offer():
                        continue
                    if ws:
                        # The footer is for the dashboard's private watch pipe only.
                        event = {"event": "films", "filmOffer": event["filmOffer"]}
                if ws:
                    await response.send_json(event)
                else:
                    await response.write(json.dumps(event).encode() + b"\n")
        except (ConnectionError, asyncio.CancelledError):
            pass
        finally:
            core.subscribers.pop(queue, None)
            if local and core.films and core.films.chosen and not any(core.subscribers.values()):
                core.films.finish()
            if ws:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)
                await response.close()
        return response

    app = web.Application(middlewares=[guard], client_max_size=128 * 1024)
    app.on_response_prepare.append(headers)
    app.router.add_post("/api/v1/action", action)
    app.router.add_get("/api/v1/events", events)
    if local:
        app.router.add_get("/api/v1/watch", events)
        app.router.add_get("/api/v1/assistant/films", film_broker)
    else:
        async def connection_check(request):
            return web.Response(text="Visus HTTPS reached. This check grants no access. "
                                "On Pair phone, tap OK again. Wait for the TV prompt, hold G20S OK for two seconds, "
                                "then release and scan the new code. A local keyboard can use F12.")

        app.router.add_get("/connection-check", connection_check)
        app.router.add_post("/api/v1/pair", pair)
        app.router.add_post("/api/v1/assistant/picks", assistant_picks)
        app.router.add_get("/api/v1/assistant/link", film_link, allow_head=False)
        app.router.add_post("/api/v1/{kind:photo|video|screen}/{operation:offer|status|cancel|chunk}", share)
        for asset in assets.iterdir():
            if asset.suffix not in {".js", ".css", ".html", ".png", ".svg", ".webmanifest", ".ico"}:
                continue
            async def serve(request, file=asset):
                return web.FileResponse(file)
            app.router.add_get("/" + asset.name, serve)
            if asset.name == "index.html":
                app.router.add_get("/", serve)
    return app
