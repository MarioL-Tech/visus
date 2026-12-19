"""Check TV prompt priority and dismissal with synthetic events. No system actions."""
import asyncio

from visus_wayland import run


REPLIES = """
case "$1" in
    remote.status) echo '{"origin":"https://visus.invalid","count":1,"remaining":0}'; exit 0 ;;
    app.status) echo '{"apps":[{"id":"jellyfin","installed":true,"name":"Jellyfin"},{"id":"spotify","installed":true,"name":"Spotify"}]}'; exit 0 ;;
    cec.status) echo '{"available":true,"power":"on"}'; exit 0 ;;
esac
"""


async def prompts(tv):
    event, keys, expect = tv.event, tv.keys, tv.expect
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
    await keys("Down", "F12")  # First press opens a dummy revoke confirmation.
    await interrupted("revoke")
    await keys("Escape")
    await expect("remote.cancel", {})

    await event("navigate", page="settings")
    await keys("Down", "Right", "Return")
    await keys("Return")  # Server address editor, empty field.
    await interrupted("server")

    # Network controllers can send Return repeatedly. Only the reserved
    # F12 should reach the stub here. This does not attest a USB device.
    await keys("Down", "Down", "Return", "Right")
    await keys("Return", "Return", "Return")
    assert not tv.calls.read_text(), "Return authorized the full browser"
    await keys("F12")
    await expect("app.spotifySignIn", {})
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
    await asyncio.sleep(.5)
    await keys("Right", "Right", "Return", "Return")
    await expect("app.launch", {"id": "jellyfin"})
    await event("navigate", page="home")
    await show("lost-connection")
    await tv.reconnect()
    await event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await keys("Right", "Right", "Return", "Return")
    await expect("app.launch", {"id": "jellyfin"})
    print("Protected prompts, Picks details, Back, timeout, reconnect and focus return passed")


run(prompts, REPLIES)
