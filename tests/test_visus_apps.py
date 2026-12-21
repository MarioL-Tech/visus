import asyncio
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

source = Path(__file__).resolve().parents[1] / "visus/core/apps.py"
spec = importlib.util.spec_from_file_location("visus_apps", source)
apps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apps)


class FakeClient:
    pid = 123
    returncode = None

    def __init__(self):
        self.done = asyncio.Event()

    def terminate(self):
        self.returncode = 0
        self.done.set()

    async def wait(self):
        await self.done.wait()
        return self.returncode


class TestApps(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        with patch.dict(apps.os.environ, XDG_DATA_HOME=tmp.name):
            self.clients = apps.Apps()
        self.addAsyncCleanup(self.clients.close)
        self.call = self.clients.handle
        self.enterContext(patch.object(apps.shutil, "which", side_effect=lambda name: name))
        self.spawn = self.enterContext(patch.object(asyncio, "create_subprocess_exec"))
        self.spawn.side_effect = lambda *args, **kwargs: FakeClient()

    async def test_native_client(self):
        url = "https://jelly.example.com:8920/base"
        result = await self.call("app.server", {"url": url})
        self.assertEqual(result["server"], url)
        root = self.root / "jellyfin-desktop"
        uid = json.loads((root / "profiles.json").read_text())["defaultProfile"]
        profile = root / "profiles" / uid
        config = profile / "jellyfin-desktop.conf"
        doc = json.loads(config.read_text())
        self.assertEqual(doc, {"version": 7, "sections": {"main": {"userWebClient": url}}})
        doc["sections"]["video"] = {"hardwareDecoding": "enabled"}
        config.write_text(json.dumps(doc))
        self.assertEqual((await self.call("app.launch", {"id": "jellyfin"}))["active"], "jellyfin")
        self.assertEqual(self.spawn.call_args.args, ("jellyfin-desktop", "--tv", "--fullscreen"))
        with self.assertRaises(ValueError):
            await self.call("app.server", {"url": ""})
        await self.call("app.home", {})
        await self.call("app.server", {"url": "http://[::1]:8096"})
        self.assertEqual(json.loads(config.read_text())["sections"]["video"], doc["sections"]["video"])
        (profile / "storage.json").write_text("saved")
        status = await self.call("app.reset", {"id": "jellyfin", "confirm": True})
        self.assertEqual(status["server"], "http://[::1]:8096")
        self.assertFalse((profile / "storage.json").exists())
        self.assertEqual(next(profile.parent.glob("visus-archives/*/storage.json")).read_text(), "saved")

    async def test_browser_is_independent_and_has_no_debugging_or_supplied_url(self):
        for extra in ({"url": "https://example.org"}, {"original": True}):
            with self.assertRaises(ValueError):
                await self.call("app.launch", {"id": "browser", **extra})
        self.spawn.assert_not_called()
        await self.call("app.launch", {"id": "browser"})
        profile = self.root / "visus/chrome/browser"
        self.assertEqual(self.spawn.call_args.args, (
            "google-chrome-stable", "--ozone-platform=wayland", "--user-data-dir=" + str(profile),
            "--no-first-run", "--no-default-browser-check", source.with_name("browser.html").as_uri()))
        self.assertIsNone(self.clients.navigation)
        self.assertTrue(self.clients.full_browser)
        self.assertFalse(self.clients.signing_in)
        (profile / "fixture").write_text("browser")
        await self.call("app.home", {})
        await self.call("app.spotifySignIn", {})
        self.assertTrue(self.clients.signing_in)
        self.assertNotIn("--user-data-dir=" + str(profile), self.spawn.call_args.args)
        self.assertEqual((profile / "fixture").read_text(), "browser")

    def test_browser_input_requires_the_same_window(self):
        module = importlib.util.spec_from_file_location("browser_input", source.parents[1] / "browser_input.py")
        helper = importlib.util.module_from_spec(module)
        module.loader.exec_module(helper)
        with patch.object(helper.time, "sleep"), patch.object(helper.subprocess, "run") as send, \
                patch.object(helper.subprocess, "check_output") as inspect:
            good = b'{"pid":7,"address":"0x1"}'
            inspect.side_effect = [good, b'{"pid":7,"address":"0x2"}', b'{"pid":8,"address":"0x1"}']
            self.assertFalse(helper.insert("field", 7, "0x1", "dummy"))
            self.assertFalse(helper.insert("field", 7, "0x1", "dummy"))
            self.assertFalse(helper.insert("field", 7, "0x1", "line\n"))
            send.assert_not_called()
            inspect.side_effect = [good, good]
            self.assertTrue(helper.insert("field", 7, "0x1", "qü"))
            self.assertEqual(send.call_args.args[0], ["wtype", "-s", "65", "-"])
            self.assertEqual(send.call_args.kwargs["input"], "qü".encode())

    async def test_spotify_signin_uses_normal_chrome_and_existing_profile(self):
        profile = self.root / "visus/chrome/spotify"
        profile.mkdir(parents=True)
        marker = profile / "fixture"
        marker.write_text("unchanged")
        with self.assertRaises(ValueError):
            await self.call("app.spotifySignIn", {"url": "https://example.org"})
        self.spawn.assert_not_called()
        await self.call("app.spotifySignIn", {})
        self.assertTrue(self.clients.signing_in)
        self.assertEqual(self.spawn.call_args.args, (
            "google-chrome-stable", "--ozone-platform=wayland", "--user-data-dir=" + str(profile),
            "--no-first-run", "--no-default-browser-check", "https://accounts.spotify.com/en/login?continue=https%3A%2F%2Fopen.spotify.com%2F"))
        for stream in ("stdin", "stdout", "stderr"):
            self.assertEqual(self.spawn.call_args.kwargs[stream], asyncio.subprocess.DEVNULL)
        self.assertIsNone(self.clients.navigation)
        with self.assertRaises(ValueError):
            await self.call("app.launch", {"id": "spotify"})
        await self.call("app.home", {})
        self.assertFalse(self.clients.signing_in)
        await self.call("app.launch", {"id": "spotify"})
        self.assertIn("--user-data-dir=" + str(profile), self.spawn.call_args.args)
        self.assertIsNotNone(self.clients.navigation)
        self.assertEqual(marker.read_text(), "unchanged")

    async def test_spotify_signin_keyboard_lifetime_and_startup_exit(self):
        helper, chrome = FakeClient(), FakeClient()
        self.spawn.side_effect = [helper, chrome]
        launch = asyncio.create_task(self.call("app.spotifySignIn", {}))
        async with asyncio.timeout(2):
            while self.spawn.call_count < 2:
                await asyncio.sleep(.01)
        self.assertEqual(self.spawn.call_args_list[0].args,
                         ("wtype", "-M", "shift", "-m", "shift", "-s", "10000"))
        self.assertEqual(self.spawn.call_args_list[1].args[0], "google-chrome-stable")
        # A first-focus crash can occur after the old 250 ms startup check.
        await asyncio.sleep(.35)
        self.assertIsNone(helper.returncode)
        chrome.returncode = -11
        chrome.done.set()
        with self.assertRaisesRegex(ValueError, "exited during startup"):
            await launch
        self.assertTrue(helper.done.is_set())
        self.assertFalse(self.clients.active)
        self.assertFalse(self.clients.signing_in)
        self.assertEqual(self.spawn.call_count, 2)

    async def test_spotify_exit_diagnostics_separate_unrequested_exit_and_signal(self):
        for code, result in [(0, "exit=0"), (1, "exit=1"), (-11, "signal=11")]:
            with patch.object(apps.sys, "stderr", new_callable=io.StringIO) as log:
                await self.clients._start("spotify", ["fixture"], asyncio.subprocess.DEVNULL,
                                          True, startup=.01)
                self.clients.process.returncode = code
                self.clients.process.done.set()
                self.clients.report_signin_exit()
                await self.clients.close()
            lines = log.getvalue().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertRegex(lines[0], r"^spotify-signin pid=123 ms=\d+ started$")
            self.assertRegex(lines[1], rf"^spotify-signin pid=123 ms=\d+ {result}$")

    async def test_spotify_signin_releases_keyboard_on_spawn_failure(self):
        helper = FakeClient()
        self.spawn.side_effect = [helper, OSError("Chrome unavailable")]
        with self.assertRaises(OSError):
            await self.call("app.spotifySignIn", {})
        self.assertTrue(helper.done.is_set())
        self.assertFalse(self.clients.active)

    async def test_spotify_original_is_one_launch_with_the_same_profile(self):
        for app, flag in (("youtube", True), ("spotify", "yes"), ("spotify", 1)):
            with self.assertRaises(ValueError):
                await self.call("app.launch", {"id": app, "original": flag})
        self.spawn.assert_not_called()
        profile = self.root / "visus/chrome/spotify"
        profile.mkdir(parents=True)
        marker = profile / "fixture"
        marker.write_text("unchanged")
        request = {"id": "spotify", "original": True}
        await self.call("app.launch", request)
        args = self.spawn.call_args.args
        self.assertEqual(args[0], "google-chrome-stable")
        self.assertIn("--app=https://open.spotify.com/", args)
        self.assertIn("--user-data-dir=" + str(profile), args)
        self.assertIsNone(self.clients.navigation)
        self.assertEqual(self.spawn.call_args.kwargs["stdin"], asyncio.subprocess.DEVNULL)
        with self.assertRaises(ValueError):
            await self.call("app.launch", request)
        await self.call("app.home", {})
        await self.call("app.launch", {"id": "spotify"})
        self.assertIsNotNone(self.clients.navigation)
        self.assertIn("--user-data-dir=" + str(profile), self.spawn.call_args.args)
        self.assertEqual(marker.read_text(), "unchanged")

    async def test_browser_isolation_and_home(self):
        seen = set()
        for name in ("youtube", "netflix", "spotify", "prime", "joyn", "disney"):
            self.assertEqual((await self.call("app.launch", {"id": name}))["active"], name)
            args = self.spawn.call_args.args
            self.assertNotIn("--enable-spatial-navigation", args)
            self.assertFalse(any("remote-debugging-port" in arg for arg in args))
            self.assertIn("--kiosk", args)
            agents = [arg for arg in args if arg.startswith("--user-agent=")]
            if name == "youtube":
                self.assertIn("--app=https://www.youtube.com/tv", args)
                self.assertEqual(len(agents), 1)
                self.assertIn("SMART-TV", agents[0])
                self.assertEqual(args[0], "google-chrome-stable")
                self.assertIsNone(self.clients.navigation)
            else:
                self.assertEqual(agents, [])
                self.assertEqual(Path(args[1]).name, "chrome.py")
                self.assertEqual(self.spawn.call_args.kwargs["stdin"], asyncio.subprocess.PIPE)
                self.assertEqual(self.spawn.call_args.kwargs["stdout"], asyncio.subprocess.PIPE)
                self.assertIsNotNone(self.clients.navigation)
            if name == "joyn":
                self.assertIn("--app=https://www.joyn.at/", args)
            self.assertNotIn("--no-sandbox", args)
            seen.add(next(a for a in args if a.startswith("--user-data-dir=")))
        self.assertEqual(len(seen), 6)
        with self.assertRaises(ValueError):
            await self.call("app.reset", {"id": "disney", "confirm": True})
        self.assertEqual((await self.call("app.home", {}))["active"], "")
        profile = self.root / "visus/chrome/disney"
        (profile / "sample").write_text("mock")
        with self.assertRaises(ValueError):
            await self.call("app.reset", {"id": "disney", "confirm": 1})
        self.assertTrue(profile.exists())
        await self.call("app.reset", {"id": "disney", "confirm": True})
        self.assertFalse(profile.exists())
        self.assertEqual(next(profile.parent.glob("visus-archives/*/sample")).read_text(), "mock")

    async def navigation_source(self, host):
        process = Mock()
        process.stdin.drain = AsyncMock()
        process.stdout = asyncio.StreamReader()
        targets = [
            {"targetId": "other", "type": "page", "url": f"https://{host}.example.org/"},
            {"targetId": "player", "type": "page", "url": f"https://{host}/search"},
        ]
        replies = [{"targetInfos": targets}, {"sessionId": "app"}, {}, {"identifier": "1"}]
        spotify = host == "open.spotify.com"
        if spotify:
            replies[3:3] = [{}, {}]
        for i, result in enumerate(replies, 1):
            process.stdout.feed_data(json.dumps({"id": i, "result": result}).encode() + b"\0")
        if spotify:
            process.stdout.feed_data(b"x" * 80000 + b"\0")
            for session, payload in [("other", ""), ("app", "unexpected"), ("app", "")]:
                event = {"sessionId": session, "method": "Runtime.bindingCalled",
                         "params": {"name": "visusLoginPrompt", "payload": payload}}
                process.stdout.feed_data(json.dumps(event).encode() + b"\0")
        process.stdout.feed_eof()
        result = await apps.install_navigation(process, f"https://{host}/")
        self.assertEqual(result, "spotify-login-prompt" if spotify else None)
        self.assertTrue(process.stdout.at_eof())
        calls = [json.loads(c.args[0][:-1]) for c in process.stdin.write.call_args_list]
        self.assertEqual([c["method"] for c in calls], [
            "Target.getTargets", "Target.attachToTarget", "Page.enable",
            *(["Runtime.enable", "Runtime.addBinding"] if spotify else []),
            "Page.addScriptToEvaluateOnNewDocument",
        ])
        if spotify:
            self.assertEqual(calls[4]["params"], {"name": "visusLoginPrompt", "executionContextName": "VisusNavigation"})
            self.assertEqual(calls[4]["sessionId"], "app")
        self.assertEqual(calls[1]["params"]["targetId"], "player")
        self.assertEqual(calls[-1]["sessionId"], "app")
        self.assertTrue(calls[-1]["params"]["runImmediately"])
        self.assertEqual(calls[-1]["params"]["worldName"], "VisusNavigation")
        return calls[-1]["params"]["source"]

    async def test_navigation_only_attaches_to_the_provider_tab(self):
        source = await self.navigation_source("open.spotify.com")
        self.assertIn('location.origin === "https://open.spotify.com"', source)
        self.assertIn('else if (location.origin === "https://accounts.spotify.com")', source)
        self.assertNotIn("accounts.google.com", source)
        self.assertLess(source.index("visus-search-keyboard"), source.index("function catalogTargets"))
        self.assertIn("visus-login-keyboard", source)

    async def test_netflix_login_keyboard_scope_and_order(self):
        source = await self.navigation_source("www.netflix.com")
        self.assertIn('location.origin === "https://www.netflix.com"', source)
        self.assertLess(source.index("data-visus-consent-focus"), source.index("visus-login-keyboard"))
        self.assertLess(source.index("visus-login-keyboard"), source.index("function catalogTargets"))
        self.assertNotIn("visus-login-keyboard", await self.navigation_source("www.joyn.at"))

    async def test_catalog_search_keyboard_scope_and_order(self):
        for host in ("www.primevideo.com", "www.disneyplus.com"):
            source = await self.navigation_source(host)
            self.assertTrue(source.startswith(f'if (location.origin === "https://{host}")'))
            self.assertLess(source.index("data-visus-consent-focus"), source.index("visus-search-keyboard"))
            self.assertLess(source.index("visus-search-keyboard"), source.index("function catalogTargets"))
            self.assertNotIn("else if (location.origin", source)

    async def test_failed_reset_keeps_original_profile(self):
        await self.call("app.server", {"url": "https://jelly.example.com/"})
        config = next(self.root.rglob("jellyfin-desktop.conf"))
        saved = config.read_bytes()
        with patch.object(apps, "save_json", side_effect=OSError("No space")):
            with self.assertRaises(OSError):
                await self.call("app.reset", {"id": "jellyfin", "confirm": True})
        self.assertEqual(config.read_bytes(), saved)

    async def test_unavailable_client(self):
        with patch.object(apps.shutil, "which", return_value=None):
            status = await self.call("app.status", {})
            self.assertFalse(any(item["installed"] for item in status["apps"]))
            self.assertFalse(status["localInstalled"])
            with self.assertRaises(ValueError):
                await self.call("app.launch", {"id": "youtube"})
        self.spawn.assert_not_called()

    async def test_input_validation(self):
        for value in ("../a", "javascript:alert(1)", "http://me:password@host", "https://host?token=x",
                      "https://host/#x", "http://host:99999", "http://host\\evil", None, 1):
            with self.assertRaises(ValueError):
                await self.call("app.server", {"url": value})
        for action in ("app.launch", "app.reset"):
            with self.assertRaises(ValueError):
                await self.call(action, {"id": "../other", "confirm": True})
        self.spawn.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    async def test_broken_settings_are_preserved(self):
        await self.call("app.server", {"url": "https://example.com"})
        config = next(self.root.rglob("jellyfin-desktop.conf"))
        config.write_text("invalid")
        self.assertIsNone((await self.call("app.status", {}))["server"])
        with self.assertRaises(ValueError):
            await self.call("app.server", {"url": ""})
        self.assertEqual(config.read_text(), "invalid")
