"""Consumer-key actions and the TV's own quick menu, not a generic UI action map."""
import asyncio
import json

from apps import CLIENTS
from media import VOLUME, input_event, run
from transport import save


class Handset:
    def __init__(self, core, config):
        self.core = core
        self.path = config / "handset.json"
        self.menu_id = None
        self.typing_for = None
        self.menu_browser = None
        self.menu_player = None
        self.enter_window = None
        self.buttons = []
        try:
            self.tv_volume = json.loads(self.path.read_text()) == {"tvVolume": True}
        except (OSError, ValueError):
            self.tv_volume = False

    def menu(self, confirm=False, hdmi=False, enter_window=None):
        if self.core.prompt_active():
            return
        current = self.core.overlays.handle("status", {})["overlay"]
        if current and current["focus"]:
            if current["id"] == self.menu_id:
                self.core.overlay("dismiss", {"id": self.menu_id, "revision": current["revision"]})
            return
        choices = [("Home", "home"), ("Settings", "settings")]
        if not self.core.media.active:
            choices.append(("Smart Home", "smart"))
        if self.core.media.apps.full_browser:
            fields = [("Type in focused field", "field"), ("Next field", "tab"), ("Previous field", "backtab")]
            scroll = [("Scroll down", "scrollDown"), ("Scroll up", "scrollUp")]
            pointer = ("Toggle pointer", "pointer")
            tab = ("Next tab", "nextTab")
            if self.core.media.apps.signing_in:
                choices = fields + scroll + [tab, pointer]
                if self.core.media.apps.active == "spotify":
                    choices.insert(1, ("Return to Spotify", "returnSpotify"))
                else:
                    choices.append(("Close sign-in", "home"))
                if enter_window:
                    choices.insert(1, ("Send Enter", "enter"))
            else:
                choices = [("Address or search", "address"), pointer] + scroll + fields + [
                    tab, ("Close browser", "home")]
        elif self.core.media.active:
            web = self.core.media.active in CLIENTS and self.core.media.active not in ("youtube", "jellyfin")
            choices += [("Play / pause", "playpause"), ("Search keyboard", "keyboard") if web else ("Stop", "stop")]
            if self.core.media.active != "youtube":
                choices += [("−10 seconds", "rewind"), ("+10 seconds", "forward")]
        elif self.core.media.spotify_pid:
            choices += [("Play / pause Spotify", "playpause"), ("Close Spotify", "stop")]
        if not self.core.media.active:
            choices.append(("Toggle pointer", "pointer"))
            choices.append(("Screensaver", "saver"))
        target = "TV" if self.tv_volume else "Visus"
        television = [("Use Visus HDMI", "source"), ("TV input", "input"),
                      ("Wake TV", "on"), ("TV standby…", "standby")]
        browser = self.core.media.active in CLIENTS and self.core.media.active != "jellyfin"
        page_controls = browser and not self.core.media.apps.full_browser
        if page_controls:
            choices += [("Next field", "tab"), ("Previous field", "backtab"), ("Toggle pointer", "pointer")]
        choices += [(target + " mute", "mute"), ("Volume keys: " + target, "target")]
        choices.append(("TV controls…", "television"))
        if hdmi:
            # A second OK must not switch inputs or wake the TV.
            choices = [("Back to menu", "menu")] + television
        if confirm:
            choices = [("Cancel", "cancel"), ("Put TV in standby", "confirm")]
        result = self.core.overlays.handle("show", {
            "type": "ui", "title": "TV standby?" if confirm else "TV controls" if hdmi else "Quick settings",
            "focus": True, "duration": 20000,
            "components": [{"kind": "grid", "id": "buttons",
                            "items": [label for label, _ in choices]}],
        })
        self.menu_id = result["overlay"]["id"]
        self.menu_browser = self.core.media.apps.process if browser else None
        self.menu_player = self.core.media.control_target
        self.enter_window = enter_window
        self.typing_for = None
        self.buttons = [button for _, button in choices]
        self.core.emit("overlay", layers=self.core.overlay("status", {}))

    async def choose(self, data):
        # Validate the current ID, revision, component and index before dispatch.
        # Never treat a generic overlay (even one with identical labels) as ours.
        if data.get("revision") != 1:
            raise ValueError()
        self.core.overlays.handle("event", data)
        button = self.buttons[data["value"]]
        self.core.overlay("dismiss", {"id": self.menu_id, "revision": 1})
        self.menu_id = None
        if button == "returnSpotify":
            # Only this exact local menu can finish the current session.
            await self.core.return_to_spotify(self.menu_browser)
        elif button == "enter":
            await self.browser_action("enter", self.enter_window)
        elif button in ("playpause", "stop", "rewind", "forward"):
            if self.menu_player is not None:
                await self.core.playback("media.control", {"command": button}, target=self.menu_player)
        else:
            await self.press(button)

    def keyboard(self):
        app = self.core.media.active
        if (self.menu_player != self.core.media.control_target or self.core.media.apps.full_browser
                or app not in CLIENTS or app in ("youtube", "jellyfin")):
            return
        self.typing_for = self.core.media.apps.process
        result = self.core.overlays.handle("show", {
            "type": "ui", "text": "Search keyboard", "focus": True, "duration": 120000,
        })
        self.menu_id = result["overlay"]["id"]
        self.buttons = ["type"]
        self.core.emit("overlay", layers=self.core.overlay("status", {}))

    async def type_text(self, data):
        # Never submit the form automatically or replay text into another app.
        text = data["text"]
        if (self.buttons != ["type"] or not self.menu_id or data["id"] != self.menu_id
                or not isinstance(text, str) or not text.isprintable() or not 1 <= len(text) <= 128):
            raise ValueError()
        async with self.core.media.lock:
            if (self.menu_player != self.core.media.control_target or not self.core.media.active
                    or self.core.media.apps.process is not self.typing_for):
                raise ValueError()
            self.core.overlay("dismiss", {"id": data["id"], "revision": data["revision"]})
            self.menu_id = None
            self.typing_for = None
            await input_event("text", {"text": text})

    async def tv(self, action):
        result = await self.core.hardware["cec"].handle(action, {})
        if result.get("busy"):
            self.core.notify("system", "HDMI-CEC busy · try again")
        elif not result["available"]:
            self.core.notify("system", "HDMI-CEC unavailable · Menu to change volume keys")
        else:
            self.core.notify("system", "TV request sent · " + action)
        return bool(result.get("requested"))

    async def browser_key(self, key):
        apps = self.core.media.apps
        layer = self.core.overlay("status", {})["overlay"]
        if not apps.full_browser:
            return False
        if layer and layer["focus"]:
            # The compositor can still have Escape bound while the menu
            # takes focus. Cancel only this prompt and discard any draft.
            if key in ("Back", "Escape") and layer["id"] == self.menu_id:
                self.core.overlay("dismiss", {"id": layer["id"], "revision": layer["revision"]})
                return True
            return False
        # History can be empty or trap the user in redirects. Back must
        # always reach Visus without depending on the page or focused tab.
        action = {"Up": "backtab", "Down": "tab", "Right": "field", "Left": "history",
                  "Back": "home", "Escape": "home"}.get(key)
        if not action:
            return False
        if action == "home":
            apps.signin_event("back-request")
        self.menu_browser = apps.process
        await self.press(action)
        return True

    async def chrome_window(self, process):
        window = json.loads(await run("hyprctl", "-j", "activewindow"))
        if isinstance(window, dict) and window.get("pid") == process.pid and window.get("address"):
            return window["address"]
        return None

    async def browser_action(self, action, enter_window=None):
        apps = self.core.media.apps
        process = self.menu_browser
        async with self.core.media.lock:
            if not apps.full_browser or apps.process is not process:
                return
            if action == "address" and apps.signing_in:
                return
            # Restore Chrome focus after the menu closes. Never inspect a page.
            await asyncio.sleep(.15)
            layer = self.core.overlay("status", {})["overlay"]
            if not apps.full_browser or (layer and layer["focus"]):
                return
            # Release modifiers before the virtual keyboard disconnects.
            # Otherwise Hyprland can miss the next unmodified Back or Home.
            shortcuts = {
                "history": ["-M", "alt", "-k", "Left", "-m", "alt"],
                "nextTab": ["-M", "ctrl", "-k", "Tab", "-m", "ctrl"],
                "scrollUp": ["-k", "Page_Up"],
                "scrollDown": ["-k", "Page_Down"],
            }
            if action in shortcuts:
                await run("wtype", "-s", "65", *shortcuts[action], "-s", "20")
                return
            address = await self.chrome_window(process)
            if not address or not apps.full_browser or apps.process is not process:
                if apps.process is process and apps.active:
                    apps.signin_event("focus-mismatch")
                raise ValueError("Chrome lost focus")
            if action == "enter":
                if (apps.signing_in and apps.active == "spotify" and address == enter_window
                        and not self.core.overlay("status", {})["overlay"]):
                    await input_event("key", {"key": "Return"})
                return
            self.target = [str(process.pid), address]
            result = self.core.overlays.handle("show", {
                "type": "ui", "text": "Chrome keyboard", "focus": True, "duration": 120000,
            })
            self.menu_id = result["overlay"]["id"]
            self.buttons = [action]
            self.core.emit("overlay", private=True, layers=self.core.overlay("status", {}))

    async def press(self, button):
        apps = self.core.media.apps
        spotify_signin = apps.signing_in and apps.active == "spotify"
        if button == "ok" and spotify_signin:
            # Route overlay OK by ID so a disappearing panel cannot leak Enter.
            layer = self.core.overlay("status", {})["overlay"]
            if layer and layer["focus"]:
                if layer["id"] == self.menu_id and apps.process is self.menu_browser:
                    self.core.emit("signin-ok", private=True, id=layer["id"])
            else:
                # On the page OK activates the focused control. Right opens
                # the keyboard. Never forward a delayed OK to a new session.
                process = apps.process
                async with self.core.media.lock:
                    if apps.process is not process or not apps.signing_in:
                        return
                    if not await self.chrome_window(process):
                        apps.signin_event("focus-mismatch")
                        raise ValueError("Chrome lost focus")
                    layer = self.core.overlay("status", {})["overlay"]
                    if apps.signing_in and not (layer and layer["focus"]):
                        await input_event("key", {"key": "Return"})
        elif button == "menu":
            address = None
            if spotify_signin:
                layer = self.core.overlay("status", {})["overlay"]
                if not (layer and layer["focus"]):
                    process = apps.process
                    # Keep Close sign-in available if the compositor cannot
                    # identify the current window. Omit Send Enter in that case.
                    try:
                        address = await self.chrome_window(process)
                    except (OSError, RuntimeError, TimeoutError, ValueError):
                        pass
                    if apps.process is not process or not apps.signing_in:
                        return
            self.menu(enter_window=address)
        elif button == "television":
            self.menu(hdmi=True)
        elif button == "smart":
            if not self.core.media.active and not self.core.prompt_active():
                self.core.emit("smart-home", private=True)
        elif button in ("field", "address", "history", "scrollUp", "scrollDown", "nextTab"):
            await self.browser_action(button)
        elif button in ("tab", "backtab"):
            # A single explicit remote press moves native focus after the
            # menu releases it. No text, page inspection or form submission.
            process = self.menu_browser
            async with self.core.media.lock:
                media = self.core.media
                if (media.active in CLIENTS and media.apps.process is process
                        and not self.core.player_keys_blocked()):
                    keys = ["-k", "Tab"]
                    if button == "backtab":
                        keys = ["-M", "shift", *keys, "-m", "shift"]
                    await run("wtype", "-s", "150", *keys, "-s", "20")
        elif button == "pointer":
            if await run("hyprctl", "eval", "visusTogglePointer()") != "ok":
                raise RuntimeError("Could not switch pointer mode")
        elif button == "keyboard":
            self.keyboard()
        elif button == "saver" and not self.core.media.active:
            self.core.emit("saver", private=True)
        elif button in ("ok", "back"):
            if button != "back" or not await self.browser_key("Back"):
                await input_event("key", {"key": "Return" if button == "ok" else "Back"})
        elif button in ("home", "settings"):
            await self.core.playback("app.home", {})
            if button == "settings":
                self.core.emit("navigate", private=True, page="settings")
        elif button in ("playpause", "stop", "rewind", "forward"):
            if self.core.media.active or self.core.media.spotify_pid:
                await self.core.playback("media.control", {"command": button})
        elif button == "target":
            if not self.tv_volume and not await self.tv("status"):
                return
            save(self.path, {"tvVolume": not self.tv_volume})
            self.tv_volume = not self.tv_volume
            self.core.notify("system", "Volume keys: " + ("TV via HDMI-CEC" if self.tv_volume else "Visus"))
        elif button in VOLUME:
            if self.tv_volume:
                await self.tv({"up": "louder", "down": "quieter", "mute": "mute"}[button])
            else:
                await self.core.handle("volume.control", {"command": button}, True)
        elif button in ("source", "input", "on"):
            await self.tv(button)
        elif button == "standby":
            self.menu(confirm=True)
        elif button == "confirm":
            await self.tv("standby")
        elif button != "cancel":
            raise ValueError()
