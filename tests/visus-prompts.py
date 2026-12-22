"""Check TV prompt priority and dismissal with synthetic events. No system actions."""
import asyncio
import sys

from visus_wayland import DASHBOARD, run


REPLIES = """
case "$1" in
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
        await event("overlay", layers={"overlay": layer})
        return ref

    async def interrupted(identifier):
        ref = await show(identifier)
        await expect("overlay.dismiss", ref)
        await keys("Escape")
        assert not tv.calls.read_text(), "Back leaked into a dismissed overlay"

    # No confirmation key is sent to any power prompt. systemctl is stubbed.
    await event("navigate", page="power")
    await keys("Return")
    await interrupted("local-power")
    await event("power", command="reboot")
    await expect("overlay.dismiss", await show("phone-power"))
    await keys("Escape")
    await expect("power.cancel", {})

    await event("navigate", page="settings")
    await keys("Down", "Right", "Right", "Return")
    await keys("Down", "Down", "F12")  # First press opens a dummy revoke-all confirmation.
    await interrupted("revoke")
    await keys("Escape")
    await expect("remote.cancel", {})

    await event("navigate", page="settings")
    await keys("Down", "Right", "Return")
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
    await keys("F12")
    await expect("app.server", {"url": "https://w"})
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
    await keys("Down", "Right", "Return", "Return", "Down")
    await keys("Return", "Down", "Return")  # https://1
    await keys("Down", "Down", "Down", *(["Right"] * 9), "Return")
    assert not tv.calls.read_text(), "Done saved the address"
    await keys("Return")
    await expect("app.server", {"url": "https://1"})
    listener.close()
    assert attempts.empty()
    await asyncio.wait_for(listener.wait_closed(), 3)
    print("Protected prompts, server keyboard, Chrome approval, Picks, Back and focus return passed")


run(prompts, REPLIES)
