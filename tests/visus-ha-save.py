"""Fictional Home Assistant form, private seat, client and disposable approval socket."""
import asyncio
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


run(check, REPLIES)
