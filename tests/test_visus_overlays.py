import unittest
from unittest.mock import patch

from visus.core.overlays import Overlays


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.api = Overlays()

    def show(self, **data):
        overlay = self.api.handle("show", data)["overlay"]
        self.ref = {key: overlay[key] for key in ("id", "revision")}
        return overlay

    def snapshot(self):
        return self.api.handle("status", {})["overlay"]

    @patch("visus.core.overlays.time.monotonic")
    def test_expiry_and_passive_notifications(self, clock):
        clock.return_value = 40
        for kind in ("volume", "network", "system", "ha", "media"):
            item = self.show(type=kind, text="Example", value=70, duration=1500)
            self.assertFalse(item["focus"])
            self.assertEqual(item["position"], "top-right")
        clock.return_value = 41
        self.assertEqual(self.snapshot()["remainingMs"], 500)
        clock.return_value = 41.5
        self.assertIsNone(self.snapshot())
        with self.assertRaises(ValueError):
            self.api.handle("dismiss", self.ref)

    def test_focused_confirmation_default_and_replay(self):
        item = self.show(type="confirmation", text="Continue?")
        self.assertTrue(item["focus"])
        self.assertEqual(self.show(text="Network changed")["id"], item["id"])
        for value in (1, "yes", None):
            with self.assertRaises(ValueError):
                self.api.handle("event", dict(self.ref, component="decision", value=value))
        data = dict(self.ref, component="decision", value=False)
        self.assertEqual(self.api.handle("event", data), {"overlay": None, "event": data})
        with self.assertRaises(ValueError):
            self.api.handle("event", data)

    def test_update_is_atomic_and_rejects_stale_events(self):
        items = [{"kind": "text", "id": "desc", "text": "<img src='file:///'>"},
                 {"kind": "progress", "id": "progress", "text": "Playback", "value": 10},
                 {"kind": "image", "id": "art", "asset": "aurora"}]
        snapshot = self.show(type="media", components=items)
        items.clear()
        snapshot["components"].clear()
        self.assertEqual(len(self.snapshot()["components"]), 3)
        for change in ({"component": "progress", "patch": {"value": -1}},
                       {"component": "art", "patch": {"asset": "file:///etc/passwd"}},
                       {"patch": {"focus": True}}, {"patch": {"command": "poweroff"}},
                       {"component": "desc", "patch": {"id": "other"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.api.handle("update", {**self.ref, **change})
        self.assertEqual(self.snapshot()["components"][1]["value"], 10)
        changed = self.api.handle("update", dict(self.ref, component="progress", patch={"value": 55}))
        self.assertEqual(changed["overlay"]["components"][1]["value"], 55)
        with self.assertRaises(ValueError):
            self.api.handle("dismiss", self.ref)
        self.ref["revision"] = 2
        updated = self.api.handle("update", dict(self.ref, patch={"title": "Film"}))
        self.assertEqual(updated["overlay"]["title"], "Film")
        self.assertIsNone(self.api.handle("dismiss", dict(self.ref, revision=3))["overlay"])

    def test_typed_interactions(self):
        self.show(type="ui", focus=True, components=[
            {"id": "info", "kind": "card", "text": "Movies", "detail": "Local"},
            {"id": "movie", "kind": "recommendation", "text": "Movie", "asset": "film"},
            {"id": "play", "kind": "button", "text": "Play"},
            {"id": "series", "kind": "grid", "items": ["One", "Two"]},
            {"id": "tracks", "kind": "list", "items": ["Audio"]},
            {"id": "level", "kind": "slider", "text": "Volume", "value": 55},
        ])
        for event in ({"component": "info"}, {"component": "unknown"},
                      {"component": "series", "value": 2}, {"component": "tracks", "value": False},
                      {"component": "play", "value": None}, {"component": "play", "command": "sh"},
                      {"component": "level", "value": 101}):
            with self.subTest(event=event), self.assertRaises(ValueError):
                self.api.handle("event", {**self.ref, **event})
        for event in ({"component": "movie"}, {"component": "play"},
                      {"component": "series", "value": 1}, {"component": "tracks", "value": 0},
                      {"component": "level", "value": 60}):
            payload = {**self.ref, **event}
            self.assertEqual(self.api.handle("event", payload)["event"], payload)
        self.assertEqual(self.snapshot()["components"][-1]["value"], 60)
        self.assertEqual(self.snapshot()["revision"], 2)

    def test_movie_picks_are_bounded_and_revision_checked(self):
        film = {"kind": "recommendation", "id": "movie", "text": "Late Checkout",
                "detail": "94 min", "reason": "A light comedy."}
        more = {"kind": "button", "id": "more", "text": "Show more"}
        self.show(type="picks", focus=True, components=[film, more])
        for component in ("movie", "more"):
            event = dict(self.ref, component=component)
            self.assertEqual(self.api.handle("event", event)["event"], event)
        for items in ([], [more], [more, film], [film, film],
                      [dict(film, id=f"film{i}") for i in range(5)],
                      [dict(film, reason="x" * 201)], [dict(film, command="launch")],
                      [dict(film, asset="https://example.org/poster")]):
            with self.subTest(items=items), self.assertRaises(ValueError):
                self.api.handle("update", dict(self.ref, patch={"components": items}))
        self.assertEqual(self.snapshot()["revision"], 1)
        self.api.handle("update", dict(self.ref, patch={"components": [dict(film, id="next")]}))
        with self.assertRaises(ValueError):
            self.api.handle("event", dict(self.ref, component="movie"))
        with self.assertRaises(ValueError):
            self.api.handle("event", dict(self.ref, revision=2, component="movie"))

    def test_movie_picks_cannot_displace_a_dialog(self):
        item = {"kind": "recommendation", "id": "movie", "text": "Tonight"}
        for values in ({"focus": False}, {"focus": True, "position": "top-left"}):
            with self.assertRaises(ValueError):
                self.show(type="picks", components=[item], **values)
        before = self.show(type="confirmation", text="Continue?")
        with self.assertRaises(ValueError):
            self.show(type="picks", focus=True, components=[item])
        self.assertEqual(self.snapshot()["id"], before["id"])

    def test_invalid_shapes_and_non_data_fields(self):
        for item in ({"kind": "qml", "text": "Hello"}, {"kind": "image", "asset": "https://example.test/"},
                     {"kind": "image", "asset": "../aurora.jpg"}, {"kind": "grid", "items": [1]},
                     {"kind": "list", "items": ["Item"] * 7}, {"kind": "text", "text": "Hi", "onClicked": "action"},
                     {"kind": "button", "text": "No focus"}, {"kind": "slider", "value": True},
                     {"kind": [], "text": "Hello"}):
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.show(components=[dict(item, id="test")])
        duplicate = {"kind": "text", "text": "Hi", "id": "foo"}
        for data in ({"components": [duplicate, duplicate]}, {"focus": True}, {"duration": True},
                     {"duration": 120001}, {"value": float("nan")}, {"position": "fullscreen"},
                     {"text": "x" * 161}, {"title": "\u202e"}, {"type": "confirmation", "focus": False},
                     {"type": {}}, {"id": "custom"}, {"__proto__": {}}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.show(**{"text": "test", **data})
        self.assertIsNone(self.snapshot())
