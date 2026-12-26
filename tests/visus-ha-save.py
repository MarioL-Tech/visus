"""Fictional Home Assistant form, private seat, client and disposable approval socket."""
import asyncio
import re
import shutil
import sys

from visus_wayland import DASHBOARD, run

# No real helper or server. Compare stdin in memory, persist only a marker.
REPLIES = """
case "$1" in
    ha.status)
        echo '{"url":"https://ha.invalid","entities":[]}'
        exit 0 ;;
    ha.configure)
        if [ "$#" != 1 ]; then echo unexpected-argument >> calls; exit 1; fi
        IFS= read -r line || exit 1
        case "$line" in
            '{"url":"https://ha.invalid","token":"qqq"}') echo saved >> calls ;;
            '{"forget":true}') echo forgot >> calls ;;
            *) echo unexpected >> calls ;;
        esac
        echo '{"url":"https://ha.invalid","entities":[]}'
        exit 0 ;;
esac
"""


async def check(tv):
    root = tv.calls.parent
    tv.start("wtype", "-s", "90000")
    helper = root / "visus-ha-save-approval"
    helper.write_text(f"""#!{sys.executable} -IB
import sys, time
from pathlib import Path
sys.path.insert(0, {str(DASHBOARD.parent)!r})
import visus_g20s
visus_g20s.HA_SAVE_SOCKET = "save.sock"
accepted = len(sys.argv) == 1 and visus_g20s.request("ha-save")
if Path("delay-exit").exists():
    time.sleep(2.1)
    Path("accepted" if accepted else "refused").touch()
sys.exit(0 if accepted else 1)
""")
    helper.chmod(0o700)
    attempts = asyncio.Queue()

    async def connected(reader, writer):
        attempts.put_nowait((reader, writer))

    server = await asyncio.start_unix_server(connected, str(root / "save.sock"))
    tv.stack.callback(server.close)
    keys = tv.keys

    async def snapshot(protected=True):
        await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0),
                       remoteEnabled=protected, active="")

    async def edit():
        await keys("Up", "Return", "Down", "q", "q", "q", "Down")

    async def arm():
        await keys("Return")
        reader, writer = await asyncio.wait_for(attempts.get(), 3)
        writer.write(b"ready\n")
        await writer.drain()
        assert await asyncio.wait_for(reader.readexactly(1), 3) == b"A"
        assert attempts.empty() and not tv.calls.stat().st_size
        return reader, writer

    async def cancel(pair):
        reader, writer = pair
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()
        assert attempts.empty() and not tv.calls.stat().st_size

    async def reply(pair, value=b"ha-save\n", *, denial=False):
        reader, writer = pair
        writer.write(value)
        await writer.drain()
        try:
            writer.write_eof()
            assert await asyncio.wait_for(reader.read(), 3) == b""
        except ConnectionResetError:
            # A refusal can close with unread bytes from the fake peer.
            if not denial:
                raise
        writer.close()
        await asyncio.sleep(.35)

    async def expect(marker):
        await tv.wait_for(lambda: tv.calls.stat().st_size)
        assert tv.calls.read_text().splitlines() == [marker], "Wrong or repeated setup action"
        assert attempts.empty(), "Unexpected approval request"
        assert b"qqq" not in (root / "log").read_bytes()
        tv.calls.write_text("")

    await snapshot()
    await tv.event("smart-home")
    await edit()
    # A buffered success arriving with ready must not pass even when
    # the helper exits after the minimum UI interval.
    delay = root / "delay-exit"
    delay.touch()
    await keys("Return")
    pair = await asyncio.wait_for(attempts.get(), 3)
    await reply(pair, b"ready\nha-save\n", denial=True)
    await tv.wait_for((root / "refused").exists)
    delay.unlink()
    await asyncio.sleep(.35)
    assert not tv.calls.stat().st_size
    # A phone-equivalent OK starts one prompt only. Even a matching
    # success before the minimum hold interval is too early.
    pair = await arm()
    await keys("Return", "Return")
    await reply(pair, denial=True)
    assert attempts.empty() and not tv.calls.stat().st_size
    for wrong in (b"spotify\n", b"phone\n", b"share\n", b"revoke\n", b""):
        await reply(await arm(), wrong, denial=True)
        assert not tv.calls.stat().st_size

    # Match the positive schedule so timing cannot explain this refusal.
    pair = await arm()
    await keys("Return", "Return")
    await asyncio.sleep(2.1)
    await reply(pair, b"jellyfin\n", denial=True)
    assert not tv.calls.stat().st_size
    pair = await arm()
    await keys("Up", "Down")
    await cancel(pair)
    pair = await arm()
    await keys("Escape")
    await cancel(pair)
    await edit()
    pair = await arm()
    await tv.reconnect()
    await cancel(pair)
    await snapshot()
    await keys("Return", "F12")
    assert attempts.empty() and not tv.calls.stat().st_size, "Draft survived reconnect"
    await keys("Up", "q", "q", "q", "Down")
    pair = await arm()
    await tv.event("active", active="mpv")
    await cancel(pair)
    await tv.event("active", active="")
    await keys("Return", "F12")
    assert attempts.empty() and not tv.calls.stat().st_size, "Draft survived focus loss"
    await keys("Up", "q", "q", "q", "Down")
    pair = await arm()
    await keys("Return", "Return")
    assert attempts.empty() and not tv.calls.stat().st_size
    # Simulate the receiver result only after the minimum review time.
    await asyncio.sleep(2.1)
    await reply(pair)
    await expect("saved")
    await edit()
    pair = await arm()
    await keys("F12")
    await expect("saved")
    await cancel(pair)
    await keys("Up", "Return", "Down", "Down", "Down", "Return", "Return", "F12")
    assert attempts.empty() and not tv.calls.stat().st_size, "Forget used the Save helper"
    await keys("F12")
    await expect("forgot")
    await keys("Escape")
    await snapshot(False)
    await tv.event("smart-home")
    await edit()
    await keys("Return")
    await expect("saved")
    print("HA Save: one reviewed write, F12, ordinary OK, wrong purposes, cancellation and Forget passed")


async def launches(tv):
    """Missing programs are real exec failures. Late callbacks below are injected."""
    root = tv.root
    tv.start("wtype", "-s", "90000")
    (root / "light").mkdir()
    for name in ("Panel.qml", "Glyph.qml", "Appearance.qml", "SecretKeyboard.qml",
                 "AddressKeyboard.qml", "SettingsBackdrop.qml", "light/network.jpg"):
        shutil.copyfile(DASHBOARD / name, root / name)
    helper = root / "approval"
    helper.write_text(f"""#!{sys.executable} -IB
import sys, time
if len(sys.argv) > 1:
    sys.stdin.buffer.read()
    sys.exit(1)
print("ready", flush=True)
if sys.stdin.buffer.read() != b"A":
    sys.exit(1)
time.sleep(2.1)
""")
    helper.chmod(0o700)
    sink = root / "consumer"
    sink.write_text("#!/bin/sh\n" + REPLIES + "\nexit 1\n")
    sink.chmod(0o700)

    source = (DASHBOARD / "SmartHome.qml").read_text()

    def replace(old, new):
        nonlocal source
        assert source.count(old) == 1, old
        source = source.replace(old, new)

    replace('command: ["visus-ha-save-approval"]', f'command: ["{helper}"]')
    replace('["visusctl", "ha." + action]', f'["{sink}", "ha." + action]')
    replace("id: view\n", """id: view
    property int trial: 0
    property var oldHold: null
    property var oldCall: null
    function replay() {
        const owner = saveHold, current = client, before = notice
        oldCall.started()
        oldCall.exited(0, 0)
        oldCall.startup.triggered()
        oldHold.exited(0, 0)
        oldHold.deadline.triggered()
        receive(oldCall, '{"entities":[],"url":""}')
        request("status")
        if (saveHold !== owner || client !== current || notice !== before || !reviewingSave)
            throw Error("Obsolete callback changed the new review")
        console.log("fixture replay", current ? 1 : 0)
    }
""")
    replace("hold.running = true", f"""
        trial++
        if (trial === 1) hold.command = ["{root}/missing-helper"]
        if (trial === 2) hold.command = ["{helper}", "silent"]
        hold.running = true""")
    replace("call.running = true", f"""
        if (approval && trial === 3) call.command = ["{root}/missing-client"]
        if (approval) console.log("fixture configure", trial)
        call.running = true""")
    # Keep one expired pair alive solely to deliver obsolete signals:
    # first during an unapproved review, then during the new client start.
    replace("hold.destroy()", """
        if (trial === 3) oldHold = hold
        else hold.destroy()
        console.log("fixture retired", trial, client ? 1 : 0)""")
    replace("call.destroy()", """
        if (trial === 3 && call.approval) oldCall = call
        else call.destroy()""")
    replace("approved = true", """
                if (view.trial === 4) view.replay()
                approved = true""")
    replace("if (view.client !== call || !waiting) return", """
                if (approval && view.client === call && waiting) {
                    if (view.trial === 4) view.replay()
                    if (view.trial === 5 || view.trial === 6) {
                        const box = view.trial === 5 ? address : token
                        box.insert(box.length, "x")
                        box.remove(box.length - 1, box.length)
                    }
                    if (view.trial === 7) approval.readyAt -= 15000
                    if (view.trial === 8) approval.requestedAt -= 17000
                    if (view.trial === 9) view.finishEditing()
                }
                if (view.client !== call || !waiting) return""")
    replace("sent = true", """
                sent = true
                if (approval) { console.log("fixture sent", view.trial); call.started() }""")
    replace("snapshot = reply", """
        snapshot = reply
        console.log("fixture response", call.action)""")
    assert "visusctl" not in source and "visus-ha-save-approval" not in source
    (root / "SmartHome.qml").write_text(source)
    (root / "shell.qml").write_text("""import QtQuick
import Quickshell
ShellRoot {
    FloatingWindow {
        fullscreen: true; visible: true
        SmartHome {
            anchors.fill: parent; focus: true
            coreOnline: true; localKeyRequired: true
        }
    }
}
""")
    tv.start("qs", "--path", str(root / "shell.qml"))

    def messages():
        return (root / "log").read_text(errors="replace")

    async def marker(value):
        await tv.wait_for(lambda: "fixture " + value in messages())

    async def edit():
        await tv.keys("Up", "Return", "Down", "q", "q", "q", "Down")

    await marker("response status")
    await edit()
    calls = root / "calls"
    for trial in range(1, 11):
        await tv.keys("Return")
        if trial == 3:
            await marker("configure 3")
            await asyncio.sleep(1)  # allow for the five-second client startup timer
        success = trial in (4, 10)
        await marker(f"retired {trial} {int(success)}")
        if success:
            await tv.wait_for(lambda: messages().count("fixture response configure") == (1 if trial == 4 else 2))
            assert calls.read_text().splitlines() == ["saved"]
            calls.write_text("")
        else:
            assert not calls.stat().st_size
        if trial in (4, 9):
            await edit()
    log = messages()
    assert re.findall(r"fixture replay (\d)", log) == ["0", "1"]
    assert re.findall(r"fixture configure (\d+)", log) == list(map(str, range(3, 11)))
    assert re.findall(r"fixture sent (\d+)", log) == ["4", "10"]
    assert not any(word in log for word in ("qqq", "https://ha.invalid", "TypeError", "ReferenceError",
                                             "Binding loop", "Error: "))
    print("HA missing helper, silent helper, missing client and fresh reviews passed")
    print("Injected stale/duplicate callbacks, edits, original deadlines and Back passed")


run(launches, replies=None)
run(check, REPLIES)
