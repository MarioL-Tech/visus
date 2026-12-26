"""Bounded, in-memory Visus overlay protocol. No commands or external resources."""

import re
import secrets
import time
from copy import deepcopy


TYPES = ("system", "volume", "network", "ha", "media", "confirmation", "ui", "picks")
POSITIONS = ("top-left", "top-right", "bottom-left", "bottom-right", "center")
FIELDS = {
    "text": {"text"},
    "image": {"asset"},
    "card": {"text", "detail"},
    "button": {"text"},
    "list": {"items"},
    "grid": {"items"},
    "progress": {"text", "value"},
    "slider": {"text", "value"},
    "recommendation": {"text", "detail", "asset"},
}
INTERACTIVE = ("button", "slider", "recommendation")


def require(condition, message="Invalid overlay field"):
    if not condition:
        raise ValueError(message)


def fields(data, allowed):
    require(isinstance(data, dict) and data.keys() <= allowed, "Unknown overlay field")


def text(value, limit):
    require(isinstance(value, str) and 0 < len(value) <= limit and value.strip())
    require(value.isprintable(), "Overlay text must be printable")


def percent(value):
    require(type(value) is int and 0 <= value <= 100, "Expected a percentage")


def validate_components(items, focus, picks=False):
    require(isinstance(items, list) and len(items) <= 6)
    seen = set()
    rows = 0
    for item in items:
        require(isinstance(item, dict))
        kind = item.get("kind")
        require(isinstance(kind, str) and kind in FIELDS, "Unknown component kind")
        allowed = {"id", "kind"} | FIELDS[kind]
        if picks and kind == "recommendation":
            allowed.add("reason")
            if "reason" in item:
                text(item["reason"], 200)
        fields(item, allowed)
        key = item.get("id")
        require(isinstance(key, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,31}", key))
        require(key not in seen, "Duplicate component id")
        seen.add(key)
        require(focus or kind not in INTERACTIVE, "Controls need focus")
        if "text" in FIELDS[kind]:
            text(item.get("text"), 120)
        if "detail" in item:
            text(item["detail"], 100)
        if "value" in FIELDS[kind]:
            percent(item.get("value"))
        if kind == "image" or "asset" in item:
            require(item.get("asset") in ("aurora", "film", "jellyfin", "music"))
        if kind in ("list", "grid"):
            options = item.get("items")
            require(isinstance(options, list) and 1 <= len(options) <= 12)
            for option in options:
                text(option, 48)
            rows += len(options) if kind == "list" else (len(options) + 1) // 2
        else:
            rows += 1
    require(rows <= 6, "Overlay exceeds six rows")


def validate(data):
    fields(data, {"type", "position", "duration", "focus", "title", "text", "value", "components"})
    kind = data.get("type", "system")
    require(kind in TYPES, "Unknown overlay type")
    confirm = kind == "confirmation"
    focus = data.get("focus", confirm)
    require(type(focus) is bool and (not focus or kind in ("confirmation", "ui", "picks")))
    position = data.get("position", "center" if focus else "top-right")
    require(position in POSITIONS)
    duration = data.get("duration", 30000 if focus else 4000)
    require(type(duration) is int and 500 <= duration <= 120000)
    if "title" in data:
        text(data["title"], 50)
    if "text" in data:
        text(data["text"], 160)
    if "value" in data:
        percent(data["value"])
    components = data.get("components", [])
    validate_components(components, focus, picks=kind == "picks")
    if kind == "picks":
        require(focus and position == "center" and "value" not in data)
        cards = components[:-1] if components and components[-1]["kind"] == "button" else components
        require(1 <= len(cards) <= 4 and all(c["kind"] == "recommendation" for c in cards))
    require("text" in data or components, "Empty overlay")
    if confirm:
        require(focus and not components and "value" not in data, "Invalid confirmation")
    return deepcopy({**data, "type": kind, "focus": focus, "duration": duration,
                     "position": position, "components": components})


def assistant_row(data):
    """Only free text crosses this boundary. Core chooses all UI and IDs."""
    fields(data, {"cards"})
    cards = data.get("cards")
    require(isinstance(cards, list) and 1 <= len(cards) <= 4)
    items = []
    for index, card in enumerate(cards):
        fields(card, {"title", "reason"})
        items.append({"id": f"pick{index}", "kind": "recommendation", "asset": "film",
                      "text": card["title"], "reason": card["reason"],
                      "detail": "Availability unknown"})
    return validate({"type": "picks", "focus": True, "title": "Assistant suggestions",
                     "text": "AI suggestions · OK for details · Back to dismiss",
                     "components": items})


class Overlays:
    """One visible surface. Passive notifications never replace a focused dialog."""

    def __init__(self):
        self.current = None
        self.revision = 0
        # A dialog can open and close while an input is waiting. Passive
        # notices and status reads must not invalidate that input.
        self.focus_generation = 0
        self.deadline = 0
        self.picks_until_ns = 0

    def _restart(self, candidate, now, *, updating=False):
        if candidate["type"] == "picks":
            # Validate an update and start its new lifetime at the same instant.
            boot = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
            require(not updating or boot < self.picks_until_ns, "Expired or stale overlay")
            self.picks_until_ns = boot + candidate["duration"] * 1_000_000
        else:
            self.deadline = now + candidate["duration"] / 1000
        self.current = candidate

    def _remaining(self, now):
        if self.current["type"] == "picks":
            return (self.picks_until_ns - time.clock_gettime_ns(time.CLOCK_BOOTTIME)) / 1_000_000_000
        return self.deadline - now

    @property
    def focused(self):
        return bool(self.current and self.current["focus"] and self._remaining(time.monotonic()) > 0)

    def handle(self, action: str, data: dict) -> dict:
        require(isinstance(data, dict))
        now = time.monotonic()
        if self.current and self._remaining(now) <= 0:
            self.current = None
        event = None
        if action == "status":
            fields(data, set())
        elif action == "show":
            candidate = validate(data)
            if self.current and self.current["focus"]:
                # An explicit update must name the current dialog and revision.
                require(not candidate["focus"], "Another dialog is active")
            else:
                self._restart(candidate, now)
                if candidate["focus"]:
                    self.focus_generation += 1
                self.identifier = secrets.token_hex(8)
                self.revision = 1
        else:
            require(self.current and data.get("id") == self.identifier
                    and type(data.get("revision")) is int and data["revision"] == self.revision,
                    "Expired or stale overlay")
            keys = {"id", "revision"}
            if action == "dismiss":
                fields(data, keys)
                self.current = None
            elif action == "update":
                fields(data, keys | {"patch", "component"})
                patch = data.get("patch")
                require(isinstance(patch, dict) and patch)
                candidate = deepcopy(self.current)
                if "component" in data:
                    require(not ({"id", "kind"} & patch.keys()))
                    self.component(candidate, data).update(patch)
                else:
                    require(not ({"type", "focus"} & patch.keys()))
                    candidate.update(patch)
                self._restart(validate(candidate), now, updating=True)
                self.revision += 1
            elif action == "event":
                fields(data, keys | {"component", "value"})
                require(self.current["focus"])
                value = data.get("value")
                if self.current["type"] == "confirmation":
                    require(data.get("component") == "decision" and type(value) is bool)
                    self.current = None
                else:
                    item = self.component(self.current, data)
                    kind = item["kind"]
                    if kind == "slider":
                        percent(value)
                        item["value"] = value
                        self.revision += 1
                    elif kind in ("list", "grid"):
                        require(type(value) is int and 0 <= value < len(item["items"]))
                    else:
                        require(kind in ("recommendation", "button") and "value" not in data)
                event = dict(data)
            else:
                raise ValueError("Unknown overlay action")
        snapshot = None
        if self.current:
            remaining = self._remaining(now)
            if remaining <= 0:
                self.current = None
                require(event is None, "Expired or stale overlay")
            else:
                snapshot = {**deepcopy(self.current), "id": self.identifier, "revision": self.revision,
                            "remainingMs": max(1, round(remaining * 1000))}
        return {"overlay": snapshot, **({"event": event} if event else {})}

    @staticmethod
    def component(overlay, data):
        for item in overlay["components"]:
            if item["id"] == data.get("component"):
                return item
        raise ValueError("Unknown overlay component")
