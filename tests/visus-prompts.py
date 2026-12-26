"""Check TV prompt priority and dismissal with synthetic events. No system actions."""
import asyncio
import subprocess
import sys

from visus_wayland import DASHBOARD, picks_layers, run


REPLIES = """
if [ "$1" = app.status ] && [ -f fail-status ]; then
    mv fail-status unavailable
    exit 1
fi
case "$1" in
    app.server)
        if [ "$#" != 1 ]; then echo unexpected-argument >> calls; exit 1; fi
        IFS= read -r line
        case "$line" in
            '{"url":"https://w"}') echo reviewed >> calls ;;
            '{"url":"https://1"}') echo standalone >> calls ;;
            '{"url":""}') echo cleared >> calls ;;
            *) echo unexpected-input >> calls ;;
        esac
        exit 0 ;;
    remote.status) echo '{"origin":"https://visus.invalid","count":1,"remaining":0}'; exit 0 ;;
    app.status) echo '{"apps":[{"id":"jellyfin","installed":true,"name":"Jellyfin"},{"id":"spotify","installed":true,"name":"Spotify"},{"id":"prime","installed":true,"name":"Prime Video"}]}'; exit 0 ;;
    cec.status) echo '{"available":true,"power":"on"}'; exit 0 ;;
esac
"""


async def prompts(tv):
    event, keys, expect = tv.event, tv.keys, tv.expect
    # Keep a keyboard on the private seat across focus changes. Otherwise
    # Sway can drop focus when each one-shot wtype process disconnects.
    tv.start("wtype", "-s", "120000")
    await asyncio.sleep(.5)
    # Use the packaged client logic on a private fixture socket. No real
    # service, device or Chrome process is involved.
    helper = tv.calls.parent / "visus-spotify-approval"
    helper.write_text(f"""#!{sys.executable} -B
import sys
sys.path.insert(0, {str(DASHBOARD.parent)!r})
import visus_g20s
visus_g20s.SOCKET = "test.sock"
sys.exit(0 if visus_g20s.request() else 1)
""")
    helper.chmod(0o700)
    jellyfin = tv.calls.parent / "visus-jellyfin-approval"
    jellyfin.write_text(f"""#!{sys.executable} -B
import sys
sys.path.insert(0, {str(DASHBOARD.parent)!r})
import visus_g20s
visus_g20s.JELLYFIN_SOCKET = "server.sock"
sys.exit(0 if len(sys.argv) == 1 and visus_g20s.request("jellyfin") else 1)
""")
    jellyfin.chmod(0o700)
    holds = asyncio.Queue()

    async def server_hold(reader, writer):
        writer.write(b"ready\n")
        await writer.drain()
        holds.put_nowait((reader, writer))

    server_listener = await asyncio.start_unix_server(server_hold, str(tv.calls.parent / "server.sock"))
    tv.stack.callback(server_listener.close)

    async def pending():
        return await asyncio.wait_for(holds.get(), 3)

    async def cancelled(reader, writer):
        assert await asyncio.wait_for(reader.read(), 3) == b""
        writer.close()
        assert not tv.calls.read_text(), "Cancelled hold saved a server"

    attempts = asyncio.Queue()
    async def connected(reader, writer):
        writer.write(b"ready\n")
        await writer.drain()
        attempts.put_nowait((reader, writer))
    listener = await asyncio.start_unix_server(connected, str(tv.calls.parent / "test.sock"))
    prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0)
    await event("snapshot", preferences=prefs, remoteEnabled=True, active="")

    async def show(identifier, duration=10000):
        ref = dict(id=identifier, revision=1)
        layer = dict(ref, type="picks", position="center", focus=True, remainingMs=duration,
                     components=[dict(kind="recommendation", id="film", text="Fixture")])
        await event("overlay", layers=picks_layers(layer))
        return ref

    async def interrupted(identifier):
        ref = await show(identifier)
        await expect("overlay.dismiss", ref)
        await keys("Escape")
        assert not tv.calls.read_text(), "Back leaked into a dismissed overlay"

    async def open_app_settings(interrupt=False):
        if interrupt:
            (tv.calls.parent / "fail-status").touch()
        await keys("Down", "Right", "Return")
        if interrupt:
            # A failed initial read leaves the empty panel focused.
            # Reconnecting may retry status, never the setup action.
            await tv.wait_for((tv.calls.parent / "unavailable").exists)
            await tv.reconnect()
            await keys("Return", "F12")
            assert not tv.calls.read_text(), "Empty app panel acted on an offline key"
            await event("snapshot", preferences=prefs, remoteEnabled=True, active="")
        # A slow app.status can otherwise discard OK while the model
        # is empty. Wait for the focused server row, not just the page.
        def server_ready():
            border = subprocess.check_output(
                ["grim", "-t", "ppm", "-g", "110,203 1650x8", "-"], env=tv.env)
            return border.count(bytes.fromhex("83f7d1")) > 1000
        await tv.wait_for(server_ready)

    async def saved(marker):
        await tv.wait_for(lambda: tv.calls.stat().st_size)
        assert tv.calls.read_text().strip() == marker, "Expected reviewed address only on stdin"
        log = (tv.calls.parent / "log").read_bytes()
        assert b'"url":"https://' not in log, "Address payload reached the session log"
        tv.calls.write_text("")

    # No confirmation key is sent to any power prompt. systemctl is stubbed.
    await event("navigate", page="power")
    await keys("Return")
    await interrupted("local-power")
    await event("power", command="reboot")
    await expect("overlay.dismiss", await show("phone-power"))
    await keys("Escape")
    await expect("power.cancel", {})

    await event("power", command="reboot")
    await tv.reconnect()
    await event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await keys("Escape")
    assert not tv.calls.read_text(), "Old power confirmation survived a new Core session"
    await event("power", command="poweroff")
    await keys("Escape")
    await expect("power.cancel", {})

    await event("navigate", page="settings")
    await keys("Down", "Right", "Right", "Return")
    await keys("Down", "Down", "F12")  # First press opens a dummy revoke-all confirmation.
    await interrupted("revoke")
    await keys("Escape")
    await expect("remote.cancel", {})

    await event("navigate", page="settings")
    await open_app_settings(interrupt=True)
    await keys("Return")  # Server address editor, empty field.
    await interrupted("server")

    # Address entry is local to the dialog until the separate save step.
    # No server request or real setting is involved.
    await keys("Return", "Down", "Return", "Down", "Down", "Return")  # https://q
    await keys("F12")
    assert not tv.calls.read_text(), "A draft cannot be saved before review"
    await interrupted("address-draft")  # Back discards this draft.
    await keys("Down", "Return", "Down", "Down", "Right", "Return")  # https://w
    await keys("Down", "Down", *(["Right"] * 8), "Return")  # Done
    await keys("Return", "Return")
    assert not tv.calls.read_text(), "Editing or OK saved a protected server"
    reader, writer = await pending()
    assert holds.empty() and attempts.empty()
    await keys("x", "BackSpace")  # Even a change back to the same URL disarms.
    await cancelled(reader, writer)
    for wrong in (b"spotify\n", b"phone\n", b"share\n", b"revoke\n", b"ha-save\n", b""):
        await keys("Return")
        _, writer = await pending()
        writer.write(wrong)
        await writer.drain()
        writer.close()
        await asyncio.sleep(.35)
        assert not tv.calls.read_text(), "Another purpose approved Jellyfin"
    await keys("Return")
    reader, writer = await pending()
    await keys("Down", "Escape")
    await cancelled(reader, writer)
    await keys("Return")
    reader, writer = await pending()
    await tv.reconnect()
    await cancelled(reader, writer)
    await event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await keys("Return")
    reader, writer = await pending()
    await event("active", active="mpv")
    await cancelled(reader, writer)
    await event("active", active="")
    await keys("Return")
    _, writer = await pending()
    writer.write(b"jellyfin\n")
    await writer.drain()
    writer.close()
    await saved("reviewed")
    await keys("Escape")

    # A network-equivalent Return can open the prompt, never approve it.
    await keys("Down", "Down", "Return", "Right")
    async def prompt(*buttons):
        args = [arg for key in buttons for arg in ("-k", key, "-s", "180")]
        proc = await asyncio.create_subprocess_exec("wtype", "-s", "100", *args, "-s", "900", env=tv.env)
        reader, writer = await asyncio.wait_for(attempts.get(), 3)
        return proc, reader, writer

    proc, reader, writer = await prompt("Return", "Return", "Return", "Left")
    assert await asyncio.wait_for(reader.read(), 3) == b""
    writer.close()
    assert await proc.wait() == 0
    assert attempts.empty()
    assert not tv.calls.read_text(), "Return or a changed action authorized the full browser"
    await keys("Right")
    proc, reader, writer = await prompt("Return", "Escape")
    assert await asyncio.wait_for(reader.read(), 3) == b""
    writer.close()
    assert await proc.wait() == 0
    assert not tv.calls.read_text(), "Back did not cancel approval"
    await keys("Return", "Right")
    proc, reader, writer = await prompt("Return")
    writer.write(b"denied\n")
    await writer.drain()
    writer.close()
    assert await proc.wait() == 0
    assert not tv.calls.read_text(), "Failed check launched Chrome"
    proc, reader, writer = await prompt("Return")
    await tv.reconnect()
    assert await asyncio.wait_for(reader.read(), 2) == b""
    writer.close()
    assert await proc.wait() == 0
    await keys("Return", "F12")
    assert attempts.empty() and not tv.calls.read_text(), "Offline Chrome approval"
    await event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    proc, reader, writer = await prompt("Return")
    await asyncio.sleep(.2)
    writer.write(b"spotify\n")
    await writer.drain()
    writer.close()
    await expect("app.spotifySignIn", {})
    assert await proc.wait() == 0
    await keys("F12")
    await expect("app.spotifySignIn", {})
    await keys("Escape", "Down", "Return", "Right")
    proc, reader, writer = await prompt("Return", "Return")
    await asyncio.sleep(.5)
    assert attempts.empty()
    assert not tv.calls.read_text(), "OK alone approved Prime Video"
    writer.write(b"spotify\n")  # Existing physical hold helper protocol
    await writer.drain()
    writer.close()
    await expect("app.chromeSignIn", {"id": "prime"})
    assert await proc.wait() == 0
    await keys("Escape", "Escape")

    await event("navigate", page="settings")
    await keys("Down", "Down", "Right", "Return")
    await keys("Down", "Down", "Down", "Right", "Return")
    await interrupted("standby")

    await event("navigate", page="home")
    await event("photo", photo=dict(id="offer", phase="offered", video=True, sender="test", bytes=64))
    await expect("overlay.dismiss", await show("sharing"))
    await keys("Escape")
    await expect("photo.close", {"id": "offer"})
    await event("photo", photo=None)

    # A fresh panel may use the keyboard again. First Back closes details.
    ref = await show("fresh")
    await keys("Return")
    await expect("overlay.event", dict(ref, component="film"))
    await keys("Escape")
    assert not tv.calls.read_text()
    await keys("Escape")
    await expect("overlay.dismiss", ref)
    await show("expired", 500)
    await asyncio.sleep(1)
    await keys("Right", "Right", "Return", "Return")
    await expect("app.launch", {"id": "jellyfin"})
    await event("navigate", page="home")
    await show("lost-connection")
    await tv.reconnect()
    await event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await keys("Right", "Right", "Return", "Return")
    await expect("app.launch", {"id": "jellyfin"})
    # A standalone TV without phone control retains explicit OK saving.
    await event("snapshot", preferences=prefs, remoteEnabled=False, active="")
    await event("navigate", page="settings")
    await open_app_settings()
    await keys("Return", "Down")
    await keys("Return", "Down", "Return")  # https://1
    await keys("Down", "Down", "Down", *(["Right"] * 9), "Return")
    assert not tv.calls.read_text(), "Done saved the address"
    await keys("Return")
    await saved("standalone")
    # A new Core snapshot can require physical approval while an old
    # standalone editor is still open. Never retain the weaker setting.
    await event("navigate", page="settings")
    await open_app_settings()
    await keys("Return")
    await event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await keys("Return")
    assert not tv.calls.read_text(), "Open editor missed the new local approval requirement"
    await event("snapshot", preferences=prefs, remoteEnabled=False, active="")
    await keys("Return")
    assert not tv.calls.read_text(), "Open confirmation lost its local approval requirement"
    reader, writer = await pending()
    await keys("Escape")
    await cancelled(reader, writer)
    await keys("Return", "Return")
    reader, writer = await pending()
    await keys("F12")
    await saved("cleared")
    await cancelled(reader, writer)
    await keys("Return")
    _, writer = await pending()
    writer.write(b"jellyfin\n")
    await writer.drain()
    writer.close()
    await saved("cleared")
    await keys("Return")
    reader, writer = await pending()
    await keys("Home")
    await cancelled(reader, writer)
    assert holds.empty()
    server_listener.close()
    await server_listener.wait_closed()
    listener.close()
    assert attempts.empty()
    await asyncio.wait_for(listener.wait_closed(), 3)
    print("Protected prompts, server keyboard, Chrome approval, Picks, Back and focus return passed")


run(prompts, REPLIES)


async def archive(tv):
    # The disposable seat must retain focus between individual key presses.
    tv.start("wtype", "-s", "60000")
    await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0),
                   remoteEnabled=True, active="")
    await tv.event("navigate", page="settings")
    await tv.keys("Down", "Right", "Return")
    await tv.wait_for(lambda: (tv.calls.parent / "loaded").exists())
    await tv.keys("Down")
    for watch in (True, False):
        await tv.keys("Return", "Right", "Return", "Right")
        if watch:
            await tv.reconnect()
            await tv.keys("Right")
            await tv.event("snapshot", remoteEnabled=True, active="")
        else:
            await tv.event("active", active="mpv")
            await tv.event("active", active="")
        await tv.keys("F12")  # Cancel, not Archive.
        assert not tv.calls.read_text(), "Archive choice survived interruption"
    await tv.keys("Return", "Right", "Return", "Right", "Return")
    assert not tv.calls.read_text(), "Remote OK archived a profile"
    await tv.keys("F12")
    await tv.expect("app.reset", {"id": "jellyfin", "confirm": True})
    print("Interrupted profile reset, safe default and fresh local approval passed")


run(archive, """
if [ "$1" = app.status ]; then
    echo '{"apps":[{"name":"Jellyfin","id":"jellyfin","installed":true,"profile":true}]}'
    touch loaded
    exit 0
fi
""")
