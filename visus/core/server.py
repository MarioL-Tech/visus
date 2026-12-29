"""Visus Core. Runs only in the unprivileged graphical session."""
import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import time
from typing import Protocol

from aiohttp import web

import systeminfo
from apps import CLIENTS, original_player
from cec import Cec
from handset import Handset
from homeassistant_visus import HomeAssistant
from media import FORMATS, Media, VOLUME, SINK, input_event, run
from mpris import PlaybackError
from overlays import Overlays, assistant_row
from photos import PhotoReceiver
from transport import AssistantInvite, Pairing, application, save, tls_config

# Phone tokens are full TV remotes, not administrator or AI credentials.
REMOTE = {
    "status", "remote.state", "app.launch", "app.home", "app.status", "remote.media", "media.status",
    "input.key", "input.text", "input.pointer", "volume.control", "volume.status",
    "power", "system.status", "system.display", "system.setDisplay", "system.confirmDisplay",
    "system.cancelDisplay", "ha.status", "ha.control", "overlay.status", "overlay.show",
    "overlay.update", "overlay.dismiss", "notification.show", "cec.status", "cec.source",
    "cec.input", "cec.on", "cec.standby", "cec.louder", "cec.quieter", "cec.mute",
}
DEFAULTS = ["jellyfin", "youtube", "netflix", "prime", "disney", "spotify"]


class HardwareAdapter(Protocol):
    """Optional session hardware; discovery belongs in a nonblocking worker."""
    async def start(self) -> None: ...
    async def close(self) -> None: ...
    async def handle(self, action: str, data: dict) -> dict: ...


class Core:
    def __init__(self, runtime, config):
        self.pairing = Pairing(config / "devices.json")
        self.assistant = AssistantInvite(self.pairing)
        self.films = None
        self.overlays = Overlays()
        self.media = Media(runtime)
        self.ha = HomeAssistant()
        self.hardware: dict[str, HardwareAdapter] = {"cec": Cec(self.hardware_key)}
        self.handset = Handset(self, config)
        self.remote_issue = ""
        self.remote_enabled = Path("/etc/visus/remote.json").exists()
        self.subscribers = {}
        self.photos = PhotoReceiver(runtime, self.emit)
        self.shortcuts = config / "shortcuts.json"
        self.power_deadline = 0
        self.last_active = ""
        self.last_spotify = 0
        self.handoff = 0
        self._phone_target = None
        self.browser_starting = False
        self.last_ha = None

    def invalidate_phone_media(self):
        # A review may start and finish between two reads of the same player.
        self._phone_target = None

    def phone_player(self):
        # A freshness check, not a credential. Never serialize this tuple.
        target = (self.handoff, self.media.control_target, self.photos.id, self.photos.phase,
                  self.films if self.films and self.films.chosen else None)
        if target != self._phone_target:
            self._phone_target = target
            self._media_view = secrets.token_hex(16)
        active = "shared-video" if self.photos.pipe and self.photos.pipe.player else self.media.active
        if self.photos.screen and self.photos.phase == "live":
            active = "shared-screen"
        return {"active": active, "background": "spotify" if self.media.spotify_pid else "",
                "mediaView": self._media_view}

    def check_phone_media(self, view):
        if view != self.phone_player()["mediaView"]:
            raise web.HTTPConflict(content_type="application/json",
                                   text=json.dumps({"error": "Controls changed. Check the TV and tap again."}))

    def emit(self, event, private=False, *, retired_picks=None, **fields):
        # A competing panel can close before the owner finishes reviewing.
        # Cancel at focus handoff, not only if it is still open at delivery.
        if self.films and self.films.chosen and (
                event in ("navigate", "smart-home", "power")
                or (event == "overlay" and self.overlays.focused)
                or (event == "photo" and fields.get("photo"))):
            self.films.finish(quiet=True)
        for queue, local in tuple(self.subscribers.items()):
            if private and not local:
                continue
            if queue.full():
                queue.get_nowait()
            message = {"event": event, **fields}
            if retired_picks and local:
                # Internal queue metadata, stripped before serialization.
                message["_retired_picks"] = retired_picks
            queue.put_nowait(message)

    def favorites(self):
        try:
            values = json.loads(self.shortcuts.read_text())
            if valid_shortcuts(values):
                return values
        except (ValueError, OSError):
            pass
        return DEFAULTS

    def film_offer(self):
        return self.films.id if self.films and self.films.current() else ""

    async def snapshot(self):
        return {"event": "snapshot", "active": self.media.active, "fullBrowser": self.media.apps.full_browser,
                "photo": self.photos.snapshot(),
                "spotifyPid": self.media.spotify_pid,
                "remoteEnabled": self.remote_enabled,
                "shortcuts": self.favorites(), "preferences": systeminfo.preferences(),
                "layers": self.overlay("status", {}), "filmOffer": self.film_offer()}

    def prompt_active(self):
        now = time.monotonic()
        return self.power_deadline > now or (bool(self.pairing.code) and self.pairing.expiry > now)

    def player_keys_blocked(self):
        return self.prompt_active() or self.overlays.focused

    def film_busy(self):
        return (self.photos.phase or self.prompt_active() or self.browser_starting
                or self.media.apps.full_browser or (self.films and self.media.active)
                or self.media.lock.locked()
                or self.overlay("status", {})["overlay"])

    def present_picks(self, data):
        # The HTTP handler checked the request key after reading the body.
        # Pin that same grant across validation and the final busy check.
        key = self.assistant.key
        row = assistant_row(data)
        if self.film_busy() or (self.films and self.films.ws.closed):
            raise web.HTTPConflict()
        if key:
            self.assistant.check(key)
        # No await between the final authorization check and consumption.
        if self.films:
            self.films.finish(quiet=True)
        else:
            self.assistant.cancel()
        self.overlay("show", row)

    def overlay(self, action, data):
        # Internal volume and network updates still apply during a prompt.
        # Drop their notices without emitting or queuing a replacement.
        if action == "show" and self.prompt_active():
            action, data = "status", {}
        previous = self.overlays.current
        result = self.overlays.handle(action, data)
        if result["overlay"] and result["overlay"]["id"] == self.handset.menu_id:
            result["handset"] = self.handset.buttons
            if self.handset.buttons in (["field"], ["address"]):
                result["target"] = self.handset.target
        if action != "status":
            if action == "dismiss" and previous["type"] == "picks":
                retired = {"id": self.overlays.identifier, "revision": self.overlays.revision}
                self.emit("overlay", layers=result, retired_picks=retired)
            else:
                self.emit("overlay", layers=result)
        return result

    def notify(self, kind, message):
        plain = "".join(c if c.isprintable() else " " for c in message[:150])
        self.overlay("show", {"type": kind, "text": plain.strip() or "Visus", "duration": 2800})

    async def hardware_key(self, key):
        await self.handle("input.key", {"key": key}, True)

    async def poll(self):
        while True:
            # Existing housekeeping also retires idle offers after resume,
            # even if the event-loop timer still has awake time left.
            if self.films:
                self.films.current()
            self.photos.expire()
            self.media.apps.report_signin_exit()
            player = self.media.player
            if (player or self.media.held) and not self.media.active and not self.media.lock.locked():
                # The foreground browser or mpv may have exited on its own.
                async with self.media.lock:
                    await self.media.home(keep_music=True)
                    if player and player.returncode in (1, 2, 3):
                        self.notify("system", "Could not play this file")
            active = self.media.active
            navigation = self.media.apps.navigation
            if navigation and navigation.done() and not self.media.lock.locked():
                self.media.apps.navigation = None
                if not navigation.cancelled():
                    if navigation.exception():
                        if active:
                            self.notify("system", "Arrow navigation unavailable · use the phone touchpad")
                    elif navigation.result() == "spotify-login-prompt" and active == "spotify":
                        # The player can only take the TV to the existing
                        # confirmation UI, never approve or launch Chrome.
                        async with self.media.lock:
                            await self.media.home()
                            self.publish_active()
                            self.emit("spotify-login-prompt", private=True)
                            active = self.media.active
            if not self.media.lock.locked() and (self.last_active != active or self.last_spotify != self.media.spotify_pid):
                # The local file list stays mounted behind mpv. On its
                # own exit, reveal the selected row instead of navigating
                # away. Explicit Home and Stop still navigate to Home.
                if self.last_active and not active and not (player and self.last_active == "mpv"):
                    self.emit("navigate", private=True, page="home")
                self.publish_active()
            if self.subscribers:
                state = self.ha.status()
                if self.last_ha != state:
                    if self.last_ha and self.last_ha["connected"] != state["connected"]:
                        self.notify("ha", "Home Assistant " + ("connected" if state["connected"] else "disconnected"))
                    self.emit("ha", state=state)
                    self.last_ha = state
            await asyncio.sleep(.5)

    def publish_active(self):
        # Clear an old keyboard before another app or Home receives input.
        chrome_lost = self.handset.buttons in (["field"], ["address"]) and (
            not self.media.apps.full_browser or self.media.apps.process is not self.handset.menu_browser)
        if chrome_lost:
            layer = self.overlays.handle("status", {})["overlay"]
            if layer and layer["id"] == self.handset.menu_id:
                self.overlay("dismiss", {"id": layer["id"], "revision": layer["revision"]})
            self.handset.menu_id = None
            self.handset.buttons = []
        self.last_active = self.media.active
        if self.last_active and self.films and self.films.chosen:
            self.films.finish(quiet=True)
        self.last_spotify = self.media.spotify_pid
        self.emit("active", active=self.last_active, spotifyPid=self.last_spotify, fullBrowser=self.media.apps.full_browser)

    async def finish_spotify_startup(self):
        apps = self.media.apps
        # A live process does not guarantee a Wayland window. Only check
        # for focus once the dashboard has been told to yield the screen.
        try:
            async with asyncio.timeout(5):
                while apps.active:
                    # A transient compositor IPC failure isn't a focus signal.
                    with contextlib.suppress(OSError, RuntimeError, TimeoutError, ValueError):
                        if await self.handset.chrome_window(apps.process):
                            apps.signin_event("startup-focus=matched")
                            break
                    await asyncio.sleep(.2)
        except TimeoutError:
            apps.signin_event("startup-focus=unconfirmed")
        finally:
            await apps.release_signin_keyboard()
        if not apps.active:
            apps.report_signin_exit()
            self.publish_active()
            raise ValueError("Client exited during startup")

    async def return_to_spotify(self, process):
        async with self.media.lock:
            apps = self.media.apps
            if apps.process is not process or not apps.signing_in or apps.active != "spotify":
                raise ValueError("Sign-in session ended")
            self.browser_starting = True
            try:
                # Let the menu release focus before checking the Chrome PID.
                await asyncio.sleep(.2)
                try:
                    await self.media.close_signin_window()
                except (OSError, RuntimeError, TimeoutError, ValueError):
                    self.notify("system", "Check the Chrome window, then retry Return to Spotify")
                    return
                await apps.handle("launch", {"id": "spotify"})
            finally:
                self.browser_starting = False
                self.publish_active()

    async def playback(self, action, data, *, target=None, phone_view=None):
        # Quick settings captures the player when the menu opens. Direct
        # commands capture it here, before waiting for a handoff to finish.
        from_dashboard = action in ("media.play", "spotify.control")
        if from_dashboard:
            # Even Home or switching between folders can leave the same
            # parked browser in place. Discard choices from the old UI.
            if self.photos.phase or self.power_deadline > time.monotonic() or self.overlays.focused:
                raise ValueError("TV prompt active")
            focus = self.overlays.focus_generation
            selection = self.handoff, self.media.control_target
        elif action == "media.control":
            player = target or self.media.control_target
        async with self.media.lock:
            if phone_view is not None:
                self.check_phone_media(phone_view)
            if from_dashboard:
                if selection != (self.handoff, self.media.control_target):
                    raise ValueError("Player changed")
                if focus != self.overlays.focus_generation:
                    raise ValueError("TV focus changed")
            if action == "media.control" and player != self.media.control_target:
                if target is not None:
                    return  # The old Quick settings menu was already dismissed.
                raise RuntimeError("Player changed")
            if action == "app.launch":
                if original_player(data) and (self.media.apps.active == "spotify" or self.media.held):
                    raise ValueError("Stop Spotify first")
                # Only a recognized destination can dismiss an active share.
                # Installed-client checks still happen after dismissal.
                app = data["id"]
                if app not in FORMATS and app not in CLIENTS:
                    raise ValueError()
            if self.media.held and action == "app.reset" and data.get("id") == "spotify":
                raise ValueError("Stop Spotify first")
            if action == "spotify.control":
                if (not self.media.spotify_pid or data.get("pid") != self.media.spotify_pid
                        or data.get("command") not in ("previous", "playpause", "next", "stop", "play", "pause")):
                    raise ValueError("Background player changed")
                if data["command"] not in ("play", "pause"):
                    action = "media.control"
            switching = action in ("app.home", "app.launch", "media.play") or (
                action == "media.control" and data.get("command") == "stop")
            if switching:
                self.photos.close()
            if action == "app.home" or (action == "media.control" and data.get("command") == "stop"):
                await self.media.home(keep_music=action == "app.home" or self.media.held is not None)
                layer = self.overlays.handle("status", {})["overlay"]
                if layer:
                    self.overlay("dismiss", {"id": layer["id"], "revision": layer["revision"]})
                self.pairing.code = ""
                self.emit("navigate", private=True, page="home")
            elif action in ("app.spotifySignIn", "app.chromeSignIn"):
                if self.media.active or self.media.spotify_pid or self.media.held or self.photos.phase:
                    raise ValueError("Stop playback before sign-in")
                self.browser_starting = True
                try:
                    await self.media.apps.handle(action, data)
                finally:
                    self.browser_starting = False
            elif action == "app.launch":
                if app in FORMATS:
                    await self.media.home(keep_music=True)
                    self.emit("navigate", private=True, page=app)
                else:
                    self.browser_starting = app == "browser"
                    try:
                        await self.media.launch(data)
                    finally:
                        self.browser_starting = False
            elif action == "media.play":
                await self.media.play(data)
                self.notify("media", self.media.title)
            elif action in ("media.control", "spotify.control"):
                if action == "media.control" and data["command"] not in ("playpause", "previous", "next", "rewind", "forward"):
                    raise ValueError("Invalid media control")
                # Chrome advertises seeking, but YouTube TV can pause instead.
                # Only the viewer knows whether the timeline has focus.
                if self.media.active == "youtube" and data["command"] in ("rewind", "forward"):
                    hint = "YouTube: Pause · ↑ timeline · ← / → · OK"
                    self.notify("media", hint)
                    return {"active": "youtube", "seekHint": hint}

                def current():
                    # Discovery and capability reads yield, even under media.lock.
                    if phone_view is not None and self.phone_player()["mediaView"] != phone_view:
                        return False
                    if from_dashboard:
                        return (selection == (self.handoff, self.media.control_target)
                                and focus == self.overlays.focus_generation and not self.photos.phase
                                and not self.player_keys_blocked())
                    return True

                try:
                    await self.media.control(data["command"], current=current)
                except PlaybackError as error:
                    if not self.player_keys_blocked():
                        self.notify("media", str(error))
                    raise
            elif action == "media.status":
                return {"active": self.media.active, "title": self.media.title if self.media.active == "mpv" else ""}
            elif action.startswith("app."):
                return await self.media.apps.handle(action, data)
            else:
                raise ValueError()
            if switching or action in ("app.spotifySignIn", "app.chromeSignIn"):
                self.handoff += 1
            self.publish_active()
            if action == "app.spotifySignIn":
                await self.finish_spotify_startup()
            if action in ("app.spotifySignIn", "app.chromeSignIn"):
                self.overlay("show", {"type": "system", "duration": 8000, "title": CLIENTS[self.last_active][0] + " sign-in",
                    "text": ("↑ ↓ Focus · OK Activate · → Keyboard · Menu → Return to Spotify after login"
                             if self.last_active == "spotify" else
                             "↑ ↓ Focus · → Keyboard · OK Activate · ← History · Menu Controls · Back or Home Exit")})
            elif action == "app.launch" and self.last_active and self.last_active != "browser":
                hint = "Home keeps music playing" if self.last_active == "spotify" else "Home to exit"
                self.notify("media", CLIENTS[self.last_active][0] + "   ·   " + hint)
            return {**await self.media.apps.handle("status", {}), "active": self.last_active,
                    "background": "spotify" if self.media.spotify_pid else ""}

    async def handle(self, name, data, local):
        if not local and (self.browser_starting or self.media.apps.full_browser):
            # Keep paired controllers out of the full browser and its prompts.
            if name not in ("status", "app.status", "remote.state", "media.status", "volume.status", "volume.control"):
                raise web.HTTPForbidden()
        if not local and name == "media.control":
            raise web.HTTPConflict(content_type="application/json",
                                   text=json.dumps({"error": "Reload the remote to use playback controls."}))
        if not local and name not in REMOTE:
            raise web.HTTPForbidden()
        phone_view = None
        if name == "remote.media":
            if set(data) != {"command", "mediaView"} or data["command"] not in (
                    "playpause", "previous", "next", "rewind", "forward", "stop"):
                raise ValueError("Invalid media control")
            phone_view = data["mediaView"]
            self.check_phone_media(phone_view)
            name = "media.control"
        # Stop belongs to the pending review, even without a player. Consume
        # it before waiting on media: don't close music parked behind Ask AI.
        if self.films and self.films.chosen and (
                (name == "handset.press" and data.get("button") == "stop")
                or (name == "media.control" and data.get("command") == "stop")):
            self.films.finish(quiet=True)
            return {"ok": True}
        if local and name in ("assistant.ask", "assistant.withdraw"):
            session = self.films
            if not session or not session.id or data.get("id") != session.id:
                raise web.HTTPConflict()
            if name == "assistant.ask":
                await session.choose(data)
            elif set(data) == {"id"}:
                session.finish(quiet=True)
            else:
                raise ValueError()
            return {}
        if local and name in ("assistant.invite", "assistant.link", "assistant.cancel"):
            # A restricted issuer must never supersede an owner's existing
            # ticket or presentation. Check and issue without yielding.
            if self.films and name != "assistant.cancel":
                self.films.expire()
            if name == "assistant.link" and set(data) == {"ifIdle"} and data["ifIdle"] is True:
                if self.assistant.active():
                    raise web.HTTPConflict()
            elif data:
                raise ValueError("No parameters expected")
            if name == "assistant.cancel":
                if self.films:
                    self.films.finish()
                else:
                    self.assistant.cancel()
                return {}
            if self.films:
                raise web.HTTPConflict()
            if not self.pairing.origin:
                raise ValueError("Requires the private HTTPS listener")
            issued = self.assistant.issue(link=name == "assistant.link")
            if not issued:
                raise web.HTTPConflict()
            return issued
        if not local and name == "app.launch" and ("original" in data or data.get("id") == "browser"):
            raise web.HTTPForbidden()
        if local and self.media.apps.signing_in and name in ("app.home", "handset.press", "handset.browser", "input.key"):
            self.media.apps.signin_event("first-control")
            if name == "app.home" or (name == "input.key" and data.get("key") == "Home"):
                self.media.apps.signin_event("home-request")
        group, _, action = name.partition(".")
        if group in ("photo", "video", "screen"):
            if action == "open":
                if (not self.pairing.origin or not self.pairing.devices or self.media.active
                        or self.media.lock.locked() or self.prompt_active()
                        or self.overlay("status", {})["overlay"]):
                    raise ValueError("Receiver unavailable")
                if group != "photo" and (self.media.spotify_pid or self.media.held):
                    raise ValueError("Stop music before streaming")
                self.photos.open(video=group == "video", screen=group == "screen")
                # The media lock may be free before a queued waiter resumes.
                # Do not let that old choice close or outlive this receiver.
                self.handoff += 1
            elif action == "close":
                if self.photos.id == data["id"]:
                    self.photos.close()
            elif action == "approve":
                self.photos.approve(data["id"])
            else:
                raise ValueError()
            return {}
        if name == "remote.state":
            # The phone needs no device list, account data or CPU sampling.
            try:
                audio = await self.handle("volume.status", {}, local)
            except (OSError, RuntimeError, TimeoutError, ValueError):
                audio = None
            return {**self.phone_player(), "volume": audio,
                    "confirmPower": time.monotonic() < self.power_deadline}
        if group == "remote":
            if action == "pair":
                layer = self.overlay("status", {})["overlay"]
                if layer and layer["type"] == "picks":
                    raise ValueError("Dismiss recommendations before pairing")
            if action == "revoke" and data:
                raise ValueError("Revoke all takes no device ID")
            if action == "revokeOne":
                removed = self.pairing.revoke_one(data)
                if self.photos.owner == removed:
                    self.photos.close()
                # Wake event streams to recheck membership without sending labels.
                self.emit("heartbeat")
                action = "status"
            if action in ("pair", "revoke"):
                self.photos.close()
            result = await self.pairing.local(action)
            if self.films and name in ("remote.revokeOne", "remote.revoke"):
                self.films.finish()
            return {**result, "configured": self.remote_enabled, "issue": self.remote_issue}
        if name == "status":
            return {"active": self.media.active, "homeAssistant": self.ha.connected,
                    "system": await asyncio.to_thread(systeminfo.status)}
        if name == "shortcuts.set":
            if not valid_shortcuts(data["ids"]):
                raise ValueError()
            save(self.shortcuts, data["ids"])
            self.emit("shortcuts", shortcuts=data["ids"])
            return {"shortcuts": data["ids"]}
        if group in ("app", "media") or name == "spotify.control":
            try:
                result = await self.playback(name, data, phone_view=phone_view)
                if phone_view is not None:
                    result.update(self.phone_player())
                return result
            except (OSError, RuntimeError, TimeoutError) as error:
                if name == "media.play" and isinstance(error, OSError) and error.filename == "mpv":
                    self.notify("system", "Local player unavailable")
                elif name in ("app.launch", "media.play") and self.media.apps.active == "spotify":
                    self.notify("system", "Could not switch players · Stop Spotify and try again")
                raise
        if name == "handset.browser":
            await self.handset.browser_key(data["key"])
            return {"ok": True}
        if name == "handset.press":
            button = data["button"]
            if button == "menu":
                self.photos.close()
            if button not in ("menu", "back", "ok", "up", "down", "mute", "playpause", "stop", "rewind", "forward"):
                raise ValueError()
            await self.handset.press(button)
            return {"ok": True}
        if group == "input":
            if action == "key" and data.get("key") == "Home":
                return await self.playback("app.home", {})
            if not local and time.monotonic() < self.power_deadline:
                raise web.HTTPForbidden()
            if action == "key" and data.get("key") == "Menu":
                self.photos.close()
                self.handset.menu()
                return {"ok": True}
            if local and action == "key" and await self.handset.browser_key(data.get("key")):
                return {"ok": True}
            await input_event(action, data)
            return {"ok": True}
        if group == "volume":
            if action == "control":
                await run("wpctl", *VOLUME[data["command"]])
            elif action != "status":
                raise ValueError()
            value = await run("wpctl", "get-volume", SINK)
            match = re.search(r"Volume:\s*([0-9.]+)", value)
            if not match:
                raise RuntimeError("Unknown volume")
            percent = round(float(match[1]) * 100)
            result = {"percent": percent, "muted": "[MUTED]" in value}
            if action == "control":
                self.emit("volume", **result)
                self.overlay("show", {"type": "volume", "duration": 1600,
                                      "text": "Muted" if result["muted"] else f"{percent}%",
                                      "value": min(100, percent)})
            return result
        if group == "system":
            if action != "setDisplay":
                return await asyncio.to_thread(systeminfo.handle, action, data)
            loop = asyncio.get_running_loop()

            def notify(values):
                self.emit("preferences", private=True, preferences=values)

            def recover(ticket, values):
                loop.call_soon_threadsafe(systeminfo.publish_recovery, ticket, values, notify)

            result = await asyncio.to_thread(systeminfo.handle, action, data, recover=recover)
            self.emit("preferences", preferences=systeminfo.preferences())
            return result
        if group == "ha":
            return await self.ha.handle(action, data)
        if group in self.hardware:
            return await self.hardware[group].handle(action, data)
        if name in ("overlay.show", "overlay.update", "notification.show"):
            if self.photos.phase or self.prompt_active():
                raise ValueError("Finish the TV prompt first")
        if group == "overlay":
            if not local and action == "show" and data.get("type") == "picks":
                raise web.HTTPForbidden()
            if not local and action in ("update", "dismiss"):
                shown = self.overlays.handle("status", {})["overlay"]
                if shown and shown["type"] == "picks":
                    raise web.HTTPForbidden()
            if self.handset.menu_id and data.get("id") == self.handset.menu_id:
                if action == "dismiss" and not local:
                    raise web.HTTPForbidden()
                if action == "update":
                    raise ValueError("The system menu is not editable")
                if action == "event":
                    await self.handset.choose(data)
                    return self.overlays.handle("status", {})
            return self.overlay(action, data)
        if name == "notification.show":
            return self.overlay("show", {"text": data["text"], "type": data.get("type", "system"), "focus": False})
        if name == "power" and data["command"] in ("poweroff", "reboot"):
            if not any(self.subscribers.values()):
                raise RuntimeError("No dashboard")
            await self.playback("app.home", {})
            self.power_deadline = time.monotonic() + 20
            self.emit("power", private=True, command=data["command"])
            return {"pending": True}
        if name == "power.cancel":
            self.power_deadline = 0
            return {}
        raise ValueError()


def valid_shortcuts(ids):
    return (isinstance(ids, list) and len(ids) == 6 and all(isinstance(item, str) for item in ids)
            and len(set(ids)) == 6 and set(ids) <= CLIENTS.keys() | FORMATS.keys())


async def main():
    os.umask(0o077)
    runtime = Path(os.environ["XDG_RUNTIME_DIR"]) / "visus"
    runtime.mkdir(exist_ok=True, mode=0o700)
    assets = Path(os.environ["VISUS_REMOTE_ASSETS"])
    core = Core(runtime, Path.home() / ".config/visus")
    quit_event = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, quit_event.set)
    await core.ha.start()
    for adapter in core.hardware.values():
        await adapter.start()
    worker = asyncio.create_task(core.poll())
    runners = []
    try:
        local = web.AppRunner(application(core, assets, local=True), access_log=None, shutdown_timeout=1)
        await local.setup()
        runners.append(local)
        await web.UnixSite(local, str(runtime / "core.sock")).start()
        path = Path("/etc/visus/remote.json")
        if core.remote_enabled:
            try:
                address, origin, context = tls_config(path)
                remote = web.AppRunner(application(core, assets), access_log=None, shutdown_timeout=1)
                await remote.setup()
                runners.append(remote)
                # NetworkManager can acquire the private address after login.
                while not quit_event.is_set():
                    site = web.TCPSite(remote, address, 8789, ssl_context=context)
                    try:
                        await site.start()
                        core.remote_issue = ""
                        core.pairing.origin = origin
                        break
                    except OSError:
                        await site.stop()
                        core.remote_issue = "Cannot listen on the configured address. Check the TV Wi-Fi and address reservation. Retrying in 30 seconds."
                        print("Private HTTPS bind failed; retrying in 30 seconds", flush=True)
                        with contextlib.suppress(TimeoutError):
                            await asyncio.wait_for(quit_event.wait(), 30)
            except (OSError, KeyError, TypeError, ValueError):
                core.remote_issue = "Private HTTPS setup failed. Check the TV certificate, file permissions and address configuration."
                print("Private HTTPS unavailable; check network, TLS and remote.json", flush=True)
        await quit_event.wait()
    finally:
        core.photos.close()
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker
        for runner in runners:
            await runner.cleanup()
        for adapter in core.hardware.values():
            await adapter.close()
        await core.ha.close()
        await core.media.home()


if __name__ == "__main__":
    asyncio.run(main())
