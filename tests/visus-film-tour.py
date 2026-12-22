"""Private Wayland TV + private X11 owner. Only disposable, synthetic film fixtures."""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import shlex
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from aiohttp import web
from visus_wayland import DASHBOARD, run, wait_for_dock

VISUS = DASHBOARD.parent
sys.path[:0] = [str(VISUS / "core"), str(VISUS / "companion")]
from server import Core
from transport import application
import actuarius
import films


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
            tv.start("qs", "--path", str(DASHBOARD / "shell.qml"))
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
    def __init__(self, channel, label):
        self.channel = channel
        self.label = label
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
            assert self.requests == 1 and frame["mood"] == 1
        else:
            assert frame["type"] == "film.audience" and frame["browsers"] == [self.label]
            self.audiences += 1
            assert self.audiences == 1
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
    await tv.keys("Right")
    await tv.wait_for(lambda: pixels(tv, "530,664 427x248") > 900)
    mark("Ask AI → Unwind")
    preview(tv, "01-offline")
    await offline(tv)
    assert not core.actions
    mark("OK still opens offline picks without a request")


async def offline(tv):
    await tv.keys("Return")
    await tv.wait_for(lambda: pixels(tv, "210,255 360x500") > 4000)
    await tv.keys("Escape")
    await tv.wait_for(lambda: pixels(tv, "530,664 427x248") > 900)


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
    await tv.keys("Right")
    await tv.wait_for(lambda: card(1))
    assert not core.selected and not detail()
    await tv.keys("Return")
    await tv.wait_for(detail)
    await tv.wait_for(lambda: core.selected == ["pick1"])
    preview(tv, "04-details")
    await tv.keys("Escape")
    await tv.wait_for(lambda: card(1) and not detail())
    await tv.keys("Escape")
    await tv.wait_for(lambda: not core.overlays.current)
    mark("explicit second-card OK → details only; Back restored selection then dismissed")


async def connect_tv(tv, origin):
    # Exercise the actual owner-local client. The private host receives
    # only a single ticket, never a forwarded Core control socket.
    read, write = os.pipe()
    with os.fdopen(read, "rb") as pipe:
        with os.fdopen(write, "wb") as output:
            sender = await asyncio.create_subprocess_exec(
                str(tv.root / "visusctl"), "assistant.link", stdout=output,
                stderr=asyncio.subprocess.DEVNULL, env=tv.env)
        try:
            async with asyncio.timeout(5):
                link, tls = await actuarius.private_link(pipe, origin, tv.root / "cert")
                if await sender.wait():
                    raise RuntimeError("Link not issued")
                return link, tls
        finally:
            if sender.returncode is None:
                sender.kill()
                await sender.wait()


async def walk(tv, core, channel, owner, mode, target, pairing):
    devices = (await core.pairing.local("status"))["devices"]
    assert len(devices) == 1
    trace = Trace(channel, devices[0]["id"])
    link, tls = await connect_tv(tv, core.pairing.origin)
    task = asyncio.create_task(films.run_once(
        trace, link=link, origin=core.pairing.origin, tls=tls, target_id=target,
        pairing_id=pairing, now_ms=lambda: time.time_ns() // 1000000))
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
            await tv.wait_for(lambda: pixels(tv, "530,664 427x248") > 900)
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
            await owner("logged-out" if mode.startswith("logout") else "cancelled")
            mark(mode + " → no disclosure")
        if mode == "home":
            await wait_for_dock(tv)
        else:
            await offline(tv)
        assert core.actions.count("assistant.ask") == 1
        assert core.actions.count("assistant.link") == 1
        assert set(core.actions[1:]) <= {"assistant.ask", "assistant.withdraw", "overlay.event", "overlay.dismiss"}
        assert not core.media.active and not (tv.root / "calls").read_bytes()
        mark("no playback or replay")
    finally:
        channel.close()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


MODES = ("approve", "deny-ask", "deny-show", "logout-ask", "logout-show",
         "back", "home", "focus", "window", "audience", "stop")
TOOLS = os.environ["PATH"]


@asynccontextmanager
async def private_owner(driver, code, mode):
    # The browser has no TV runtime directory, session bus or Wayland socket.
    # Only the Relay-owned fixture reads the one-use code, from an anonymous pipe.
    with tempfile.TemporaryDirectory() as home:
        env = dict(PATH=TOOLS, HOME=home, XDG_RUNTIME_DIR=home, TMPDIR=home,
                   DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", LANG="C.UTF-8")
        proc = await asyncio.create_subprocess_exec(
            "xvfb-run", "-a", "-s", "-screen 0 1280x1024x24 -nolisten tcp",
            "electron", "--ozone-platform=x11", "--disable-gpu", "--password-store=basic",
            "--user-data-dir=" + home + "/profile", str(driver), mode,
            cwd=home, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True, limit=256)
        stages = ["enrolled", "ask-ready"]
        if mode in ("approve", "deny-show", "logout-show", "hold-show"):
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
                    if await proc.stdout.readline() != (stage + "\n").encode():
                        raise RuntimeError("Unexpected owner stage")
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
        finally:
            if proc.returncode is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await proc.wait()


async def tour(tv, relay, driver, mode, preview_dir):
    if preview_dir and mode == "approve":
        preview_dir.mkdir(mode=0o700)
        tv.preview = preview_dir
    async with television(tv) as core:
        await enter(tv, core)
        scenario = {"back": "hold-ask", "home": "hold-ask",
                    "focus": "hold-ask", "window": "hold-ask", "audience": "hold-show",
                    "stop": "hold-show"}.get(mode, mode)
        origin = core.pairing.origin
        with relay.browser_launcher(origin=origin) as (adapter, code):
            async with private_owner(driver, code, scenario) as owner:
                channel = relay.Channel(adapter, relay.TARGET, relay.PAIR, origin)
                await walk(tv, core, channel, owner, mode, relay.TARGET, relay.PAIR)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("relay", type=Path, help="trusted checkout with freshly built synthetic fixture")
    parser.add_argument("--mode", choices=(*MODES, "all"), default="approve")
    parser.add_argument("--preview-dir", type=Path, help="new directory for four synthetic TV frames only")
    args = parser.parse_args()
    parent = os.getenv("VISUS_TEST_PARENT_NET")
    if (not __debug__ or not parent or parent == os.readlink("/proc/self/ns/net")
            or socket.if_nameindex() != [(1, "lo")] or not os.getuid()):
        sys.exit("Use the disposable loopback-only film tour launcher")
    tests = args.relay.resolve() / "tests"
    driver = tests / "film_owner.cjs"
    if not driver.is_file() or not (tests / "film_fixture.py").is_file():
        sys.exit("Requires Relay's private film UI fixtures")
    sys.path.insert(0, str(tests))
    import film_fixture as relay

    if not hasattr(relay, "browser_launcher") or not relay.BINARY.is_file():
        sys.exit("Requires browser_launcher and a fresh Relay fixture binary")
    for mode in MODES if args.mode == "all" else (args.mode,):
        mark(mode)
        run(lambda tv: tour(tv, relay, driver, mode, args.preview_dir), replies=None)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never include owner output, subprocess arguments or response bodies.
        sys.exit("Film tour failed: " + type(error).__name__)
