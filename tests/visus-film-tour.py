"""Private Wayland TV + private X11 owner. Only disposable, synthetic film fixtures."""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import secrets
import shlex
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from visus_display import require_private

require_private()
from aiohttp import web
from visus_wayland import DASHBOARD, run, wait_for_dock

VISUS = DASHBOARD.parent
sys.path[:0] = [str(VISUS / "core"), str(VISUS / "companion")]
from server import Core
from transport import application
import handoff
from visus_handoff import stand_in


def mark(stage):
    # No owner output, control payloads, card text, codes or URLs in reports.
    print("Film tour:", stage, flush=True)


class TourCore(Core):
    def __init__(self, root):
        super().__init__(root / "visus", root / "config-dir")
        self.actions = []
        self.selected = []
        self.publications = 0

    async def handle(self, name, data, local):
        self.actions.append(name)
        if name not in ("assistant.link", "assistant.ask", "assistant.withdraw", "overlay.event", "overlay.dismiss"):
            raise AssertionError("Unexpected dashboard action")
        result = await super().handle(name, data, local)
        if name == "overlay.event":
            self.selected.append(data["component"])
        return result

    def present_picks(self, data):
        super().present_picks(data)
        self.publications += 1


PI_CARDS = {
    "pi1": [("Evening Ferry", "A gentle trip between tiny island gardens."),
            ("Café by the Lake", "A baker and a painter share a summer studio.")],
    "pi2": [("Clock Nine", "A missing hour unites three unlikely detectives."),
            ("Platform Zero", "A stationmaster follows a trail of unsigned letters.")],
}


def observed_shell(tv):
    # Copy only the dashboard manifest. Observe visible Qt text, not just
    # Core's publication; no provider data or owner display enters this test.
    folder = tv.root / "dashboard"
    for line in (VISUS / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            dest = folder / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((DASHBOARD / name).read_bytes())
    shell = folder / "shell.qml"
    observer = """
    Timer {
        interval: 60; repeat: true; running: overlays.picking
        property int reported: -2
        onTriggered: {
            const labels = []
            function visit(item) {
                if (!item.visible || !item.opacity) return
                if (item.textFormat === Text.PlainText && item.text && !item.truncated
                        && item.contentWidth > 0 && item.contentHeight > 0
                        && item.contentWidth <= item.width + 1 && item.contentHeight <= item.height + 1)
                    labels.push({text: item.text, x: item.mapToItem(overlays.contentItem, 0, 0).x})
                for (const child of item.children) visit(child)
            }
            visit(overlays.contentItem)
            const cards = overlays.current.components
            if (cards.length !== 2) return
            const left = labels.find(l => l.text === cards[0].text)
            const right = labels.find(l => l.text === cards[1].text)
            if (!left || !right || left.x >= right.x) return
            const i = cards.findIndex(c => labels.some(l => l.text === c.reason))
            if (i >= 0 && labels.filter(l => l.text === cards[i].text).length !== 2) return
            if (reported !== i) {
                reported = i
                console.log("fixture-label-match", i)
            }
        }
    }
"""
    shell.write_text(shell.read_text().replace("ShellRoot {", "ShellRoot {" + observer, 1))
    return shell


async def rendered(tv, index):
    await tv.wait_for(lambda: f"fixture-label-match {index}" in (tv.root / "log").read_text())


@asynccontextmanager
async def television(tv):
    runtime = tv.root / "visus"
    runtime.mkdir()
    client = shlex.join([sys.executable, "-B", str(VISUS / "core/client.py")])
    (tv.root / "visusctl").write_text(f'#!/bin/sh\nexec {client} "$@"\n')
    cert, key = tv.root / "cert", tv.root / "key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-days", "1", "-keyout", key, "-out", cert], check=True, stderr=subprocess.DEVNULL)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    with patch.dict(os.environ, tv.env, clear=True), patch("systeminfo.CONFIG", tv.root / "config-dir"):
        core = TourCore(tv.root)
        local, remote = [web.AppRunner(application(core, VISUS / "remote", unix),
                                       access_log=None, shutdown_timeout=.2) for unix in (True, False)]
        await local.setup()
        await remote.setup()
        try:
            await web.UnixSite(local, str(runtime / "core.sock")).start()
            await web.TCPSite(remote, "127.0.0.1", 0, ssl_context=tls).start()
            core.pairing.origin = "https://127.0.0.1:" + str(remote.addresses[0][1])
            core.pairing.issue()
            core.pairing.redeem(core.pairing.code)
            tv.start("wtype", "-s", "180000")
            shell = observed_shell(tv) if tv.pi else DASHBOARD / "shell.qml"
            tv.start("qs", "--path", str(shell))
            await tv.wait_for(lambda: bool(core.subscribers))
            core.emit("preferences", preferences=dict(homeLayout="dock", animations=False,
                                                       wallpaper="solid", saver=0, timeout=0))
            await wait_for_dock(tv)
            yield core
        finally:
            await remote.cleanup()
            await local.cleanup()


class Trace:
    """Observe the adapter's existing exchange, never another owner review."""
    def __init__(self, channel, label, mood):
        self.channel = channel
        self.label = label
        self.mood = mood
        self.asked = asyncio.Event()
        self.requests = 0
        self.audiences = 0
        self.cards = None
        self.receipts = []

    def __getattr__(self, name):
        return getattr(self.channel, name)

    async def exchange(self, raw):
        frame = json.loads(raw)
        if frame["type"] == "film.request":
            self.requests += 1
            assert self.requests == 1 and frame["mood"] == self.mood
        else:
            assert frame["type"] == "film.audience" and frame["browsers"] == [self.label]
            self.audiences += 1
            assert self.audiences == 1
            # The real adapter can answer faster than the browser paints
            # the audience stage. Observe that stage before forwarding.
            await self.asked.wait()
        reply = await self.channel.exchange(raw)
        data = json.loads(reply)
        if data["type"] == "film.release":
            assert self.cards is None
            self.cards = data["cards"]
        return reply

    async def send(self, raw):
        frame = json.loads(raw)
        if frame["type"] == "film.receipt":
            self.receipts.append(frame["status"])
        await self.channel.send(raw)


def pixels(tv, box, color="83f7d1"):
    ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)
    return ppm.count(bytes.fromhex(color))


def preview(tv, name):
    # Only the disposable TV compositor, never the owner's X11 display.
    if getattr(tv, "preview", None):
        frame = subprocess.check_output(["grim", "-t", "png", "-"], env=tv.env)
        with (tv.preview / (name + ".png")).open("xb") as file:
            file.write(frame)


async def enter(tv, core):
    await tv.keys("Down", "Down", "Right", "Right", "Return")
    await tv.wait_for(lambda: pixels(tv, "98,664 427x248") > 900)
    await tv.keys(*(["Right"] * tv.mood))
    await tv.wait_for(lambda: pixels(tv, tv.mood_box) > 900)
    mark("Ask AI → Keep me guessing" if tv.mood == 2 else "Ask AI → Unwind")
    preview(tv, "01-offline")
    await offline(tv)
    assert not core.actions
    mark("OK still opens offline picks without a request")


async def offline(tv):
    await tv.keys("Return")
    await tv.wait_for(lambda: pixels(tv, "210,255 360x500") > 4000)
    await tv.keys("Escape")
    await tv.wait_for(lambda: pixels(tv, tv.mood_box) > 900)


async def details(tv, core, trace):
    row = core.overlays.current
    assert row and row["type"] == "picks" and core.publications == 1
    assert trace.receipts == ["accepted"] and trace.audiences == 1
    assert [{"title": c["text"], "reason": c["reason"]} for c in row["components"]] == trace.cards
    assert len(trace.cards) == 2

    def card(index):
        return pixels(tv, f"{590 + index * 378},255 360x500") > 4000

    def detail():
        return pixels(tv, "705,305 890x360", "112139") > 200000

    await tv.wait_for(lambda: card(0))
    assert not core.selected and not detail()
    preview(tv, "03-choices")
    mark("two approved titles and reasons matched; first card focused")
    expected = []
    if tv.pi:
        assert [(c["title"], c["reason"]) for c in trace.cards] == PI_CARDS[tv.pi]
        await rendered(tv, -1)
        await tv.keys("Return")
        await tv.wait_for(detail)
        await rendered(tv, 0)
        expected.append("pick0")
        await tv.wait_for(lambda: core.selected == expected)
        await tv.keys("Escape")
        await tv.wait_for(lambda: card(0) and not detail())
    await tv.keys("Right")
    await tv.wait_for(lambda: card(1))
    assert core.selected == expected and not detail()
    await tv.keys("Return")
    await tv.wait_for(detail)
    expected.append("pick1")
    await tv.wait_for(lambda: core.selected == expected)
    if tv.pi:
        await rendered(tv, 1)
        mark("ordered TV labels and both explanations matched private fixture")
    preview(tv, "04-details")
    await tv.keys("Escape")
    await tv.wait_for(lambda: card(1) and not detail())
    await tv.keys("Escape")
    await tv.wait_for(lambda: not core.overlays.current)
    mark("explicit second-card OK → details only; Back restored selection then dismissed")


async def walk(tv, core, channel, owner, mode, start):
    devices = (await core.pairing.local("status"))["devices"]
    assert len(devices) == 1
    trace = Trace(channel, devices[0]["id"], tv.mood)
    task = asyncio.create_task(start.run(trace, now_ms=lambda: time.time_ns() // 1000000))
    try:
        await tv.wait_for(lambda: core.films and core.films.id)
        assert core.actions == ["assistant.link"]
        mark("one-use owner pipe → connected TV offer")
        await tv.keys("Down")
        await tv.wait_for(lambda: pixels(tv, "122,955 310x52") > 7000)
        assert not trace.requests
        preview(tv, "02-ask")
        await tv.keys("Return")
        await owner("ask-ready")
        mark("Ask Actuarius → one mood request")
        if mode in ("approve", "deny-show", "logout-show", "audience", "stop"):
            await owner("asked")
            trace.asked.set()
        if mode in ("back", "home", "focus", "window", "audience", "stop"):
            # The waiting pill extends beyond the idle Ask button.
            await tv.wait_for(lambda: pixels(tv, "500,961 120x40") > 1200)
            assert not core.publications
        if mode == "back":
            await tv.keys("Escape")
        elif mode == "home":
            await tv.keys("Home")
        elif mode == "focus":
            core.handset.menu()
            await tv.wait_for(lambda: core.films is None)
            core.handset.menu()
        elif mode == "window":
            # No Core event: the dashboard itself must notice lost focus.
            cover = tv.root / "cover.qml"
            cover.write_text("""import QtQuick
import Quickshell
import Quickshell.Wayland
PanelWindow {
    anchors { left: true; top: true; right: true; bottom: true }
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
    color: "#180e4a"
}
""")
            panel = tv.start("qs", "--path", str(cover))
            await tv.wait_for(lambda: pixels(tv, "940,510 8x8", "180e4a") == 64)
            await tv.wait_for(lambda: core.films is None)
            panel.terminate()
            await tv.wait_for(lambda: pixels(tv, tv.mood_box) > 900)
        elif mode in ("audience", "stop"):
            await owner("show-ready")
            assert trace.audiences == 1 and not core.publications
            if mode == "stop":
                await Core.handle(core, "handset.press", {"button": "stop"}, True)
            else:
                await Core.handle(core, "remote.revokeOne", {"id": devices[0]["id"]}, True)
        result = await asyncio.wait_for(task, 30)
        assert trace.requests == 1 and not core.films and not core.assistant.key
        if mode == "approve":
            assert result == "accepted"
            await owner("accepted")
            await details(tv, core, trace)
        else:
            assert result in ("withdrawn", "declined")
            assert not trace.cards and not trace.receipts and not core.publications
            assert not core.selected and not core.overlays.current
            await owner("logged-out" if mode.startswith("logout") else "cancelled")
            mark(mode + " → no disclosure")
        if mode == "home":
            await wait_for_dock(tv)
        else:
            await offline(tv)
        assert core.actions.count("assistant.ask") == 1
        assert core.actions.count("assistant.link") == 1
        assert (tv.root / "attempts").read_text() == "start\n"
        assert set(core.actions[1:]) <= {"assistant.ask", "assistant.withdraw", "overlay.event", "overlay.dismiss"}
        assert not core.media.active and not (tv.root / "calls").read_bytes()
        mark("no playback or replay")
    finally:
        channel.close()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


MODES = ("approve", "deny-ask", "deny-show", "logout-ask", "logout-show",
         "back", "home", "focus", "window", "audience", "stop")
REJECT_BINDING = ("wrong-adapter", "wrong-channel", "lost-channel")
START_ONLY = ("deny-start", "logout-start", *REJECT_BINDING)
TOOLS = os.environ["PATH"]


@asynccontextmanager
async def private_owner(driver, code, mode, pi, enrollment):
    # The browser has no TV runtime directory, session bus or Wayland socket.
    # Only the Relay-owned fixture reads the one-use code, from an anonymous pipe.
    with tempfile.TemporaryDirectory() as home:
        env = dict(PATH=TOOLS, HOME=home, XDG_RUNTIME_DIR=home, TMPDIR=home, LANG="C.UTF-8")
        flags = []
        driver_mode = "hold-ask" if mode in REJECT_BINDING else mode
        if enrollment:
            dest = enrollment.binding
            flags.append("--fixture-start=" + ",".join((
                enrollment.adapter_id, dest.target_id, dest.pairing_id, dest.origin)))
        require_private()
        proc = await asyncio.create_subprocess_exec(
            "xvfb-run", "-a", "-s", "-screen 0 1280x1024x24 -nolisten tcp",
            "python3", "-I", "-B", str(Path(__file__).with_name("visus_display.py").resolve()), "--x11",
            "electron", "--ozone-platform=x11", "--disable-gpu", "--password-store=basic",
            "--user-data-dir=" + home + "/profile", *flags, str(driver),
            f"{pi}-{driver_mode}" if pi else driver_mode,
            cwd=home, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True, limit=256)
        stages = ["enrolled"]
        if enrollment:
            stages.append("start-ready")
            if mode not in ("deny-start", "logout-start"):
                stages.append("started")
        if mode not in START_ONLY:
            stages.append("ask-ready")
        if mode in ("approve", "deny-show", "logout-show", "hold-show"):
            if pi:
                stages.append("proposing")
            stages.extend(["asked", "show-ready"])
        if mode == "approve":
            stages.extend(["shown", "accepted"])
        else:
            stages.append("logged-out" if mode.startswith("logout") else "cancelled")

        async def until(expected):
            assert expected in stages
            async with asyncio.timeout(25):
                while stages:
                    stage = stages.pop(0)
                    actual = await proc.stdout.readline()
                    if actual != (stage + "\n").encode():
                        mark("expected " + stage + ("; cancelled" if actual == b"cancelled\n" else "; not confirmed"))
                        raise RuntimeError("Unexpected owner stage")
                    if enrollment and stage == "started":
                        enrollment.confirmed = True
                    mark("private owner: " + stage)
                    if stage == expected:
                        return

        try:
            proc.stdin.write(code.encode("ascii") + b"\n")
            await proc.stdin.drain()
            proc.stdin.close()
            await until("enrolled")
            yield until
            assert not stages and await asyncio.wait_for(proc.wait(), 8) == 0
            assert not await asyncio.wait_for(proc.stdout.read(1), 2)
        finally:
            if proc.returncode is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await proc.wait()


class TrialStart:
    """One disposable browser, enrollment, local binding and exact channel."""
    def __init__(self, adapter_id, binding, channel):
        self.adapter_id = adapter_id
        self.binding = binding
        self.channel = channel
        self.confirmed = False
        self.spent = False

    def claim(self, adapter_id, binding, channel):
        if not self.confirmed or self.spent:
            return None
        self.spent = True
        if (adapter_id != self.adapter_id or binding is not self.binding or channel is not self.channel
                or channel.current(binding.target_id, binding.pairing_id, binding.origin) is not True):
            return None
        return handoff.Start(binding)


async def private_start(tv, core, relay, owner, mode, enrollment):
    def unissued():
        assert not core.actions and not core.films and not core.assistant.key
        assert not (tv.root / "attempts").exists()
        assert not core.publications and not core.selected and not core.overlays.current

    unissued()
    await owner("start-ready")
    unissued()
    channel = enrollment.channel
    assert enrollment.claim(enrollment.adapter_id, enrollment.binding, channel) is None
    if mode in ("deny-start", "logout-start"):
        await owner("cancelled" if mode == "deny-start" else "logged-out")
        await asyncio.wait_for(channel.wait_closed(), 3)
        assert not enrollment.confirmed and not enrollment.spent
        unissued()
        return None

    await owner("started")
    assert enrollment.confirmed and not enrollment.spent
    unissued()
    adapter = enrollment.adapter_id
    binding = enrollment.binding
    if mode == "lost-channel":
        channel.close()
    if mode == "wrong-channel":
        # Same public IDs on an entirely different socket are insufficient.
        left, right = socket.socketpair()
        with left, right:
            other = relay.Channel(left, binding.target_id, binding.pairing_id, binding.origin)
            try:
                assert other.current(binding.target_id, binding.pairing_id, binding.origin)
                start = enrollment.claim(adapter, binding, other)
            finally:
                other.close()
    else:
        candidate = "0" * 32 if mode == "wrong-adapter" else adapter
        start = enrollment.claim(candidate, binding, channel)
    # A duplicate confirmation cannot create a second Start or repair a mismatch.
    assert enrollment.claim(adapter, binding, channel) is None
    if mode in REJECT_BINDING:
        assert start is None
        channel.close()
        await owner("cancelled")
        unissued()
    else:
        assert start is not None
    return start


async def tour(tv, relay, driver, mode, preview_dir, pi, worker, visible_start):
    tv.pi = pi
    tv.mood = 2 if pi == "pi2" else 1
    tv.mood_box = f"{98 + 432 * tv.mood},664 427x248"
    if preview_dir and mode == "approve":
        preview_dir.mkdir(mode=0o700)
        tv.preview = preview_dir
    async with television(tv) as core:
        await enter(tv, core)
        scenario = {"back": "hold-ask", "home": "hold-ask",
                    "focus": "hold-ask", "window": "hold-ask", "audience": "hold-show",
                    "stop": "hold-show"}.get(mode, mode)
        origin = core.pairing.origin
        options = {"pi": True} if pi else {}
        binding = stand_in(tv.root, origin, relay.TARGET, relay.PAIR)
        if visible_start:
            adapter_id = secrets.token_hex(16)
            assert adapter_id not in (relay.TARGET, relay.PAIR, "0" * 32)
            options["start"] = adapter_id
        with patch.dict(os.environ, worker), relay.browser_launcher(origin=origin, **options) as (adapter, code):
            channel = relay.Channel(adapter, relay.TARGET, relay.PAIR, origin)
            enrollment = TrialStart(adapter_id, binding, channel) if visible_start else None
            try:
                async with private_owner(driver, code, scenario, pi, enrollment) as owner:
                    if enrollment:
                        start = await private_start(tv, core, relay, owner, mode, enrollment)
                        if start is None:
                            await offline(tv)
                            assert not core.actions and not (tv.root / "attempts").exists()
                            mark(mode + " → zero issuance, offline picks available")
                            return
                    else:
                        start = handoff.Start(binding)
                    await walk(tv, core, channel, owner, mode, start)
            finally:
                channel.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("relay", type=Path, help="trusted checkout with freshly built synthetic fixture")
    parser.add_argument("--mode", choices=(*MODES, *START_ONLY, "all"), default="approve")
    parser.add_argument("--start", action="store_true", help="require the disposable private Start UI")
    parser.add_argument("--proposal", choices=("pi1", "pi2"), help="offline Pi sandbox and fake provider")
    parser.add_argument("--preview-dir", type=Path, help="new directory for four synthetic TV frames only")
    args = parser.parse_args()
    if args.mode in START_ONLY and not args.start:
        parser.error("This scenario requires --start")
    parent = os.getenv("VISUS_TEST_PARENT_NET")
    if (not __debug__ or not parent or parent == os.readlink("/proc/self/ns/net")
            or socket.if_nameindex() != [(1, "lo")] or not os.getuid()):
        sys.exit("Use the disposable loopback-only film tour launcher")
    tests = args.relay.resolve() / "tests"
    driver = tests / "film_owner.cjs"
    if not all(p.is_file() for p in (driver, tests / "film_fixture.py", tests / "display_guard.py")):
        sys.exit("Requires Relay's guarded private film UI fixtures")
    sys.path.insert(0, str(tests))
    import film_fixture as relay

    if not hasattr(relay, "browser_launcher") or not relay.BINARY.is_file():
        sys.exit("Requires browser_launcher and a fresh Relay fixture binary")
    worker = {}
    if args.proposal:
        for key in ("ATRIUM_PI_ROOT", "ATRIUM_BWRAP"):
            if not os.path.isabs(os.environ.get(key, "")):
                sys.exit("Requires trusted offline Pi and sandbox paths")
            worker[key] = os.environ[key]
        mark(args.proposal + " · synthetic provider only")
    modes = MODES + START_ONLY if args.start else MODES
    for mode in modes if args.mode == "all" else (args.mode,):
        mark(mode)
        run(lambda tv: tour(tv, relay, driver, mode, args.preview_dir, args.proposal, worker, args.start),
            replies=None)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never include owner output, subprocess arguments or response bodies.
        sys.exit("Film tour failed: " + type(error).__name__)
