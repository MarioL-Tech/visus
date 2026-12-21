"""Offline dashboard regression. Requires dbus-next, dbus-daemon, sway, qs, grim and wtype."""
import argparse
import asyncio
import subprocess

from visus_wayland import run
from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus


PLAYER = "org.mpris.MediaPlayer2.Player"
PATH = "/org/mpris/MediaPlayer2"
PROPS = "org.freedesktop.DBus.Properties"


async def player(address, pid):
    bus = await MessageBus(bus_address=address).connect()
    props = {
        "PlaybackStatus": Variant("s", "Playing"),
        "Position": Variant("x", 60_000_000),
        "Metadata": Variant("a{sv}", {"xesam:title": Variant("s", f"Test track {pid} " * 12),
                                     "mpris:length": Variant("x", 240_000_000)}),
        **{name: Variant("b", True) for name in ("CanControl", "CanPlay", "CanPause")},
    }

    def handle(msg):
        if msg.message_type != MessageType.METHOD_CALL or msg.interface != PROPS:
            return
        values = props if msg.body[0] == PLAYER else {"Identity": Variant("s", "Fixture")}
        if msg.member == "GetAll":
            return Message.new_method_return(msg, "a{sv}", [values])
        if msg.member == "Get" and msg.body[1] in values:
            return Message.new_method_return(msg, "v", [values[msg.body[1]]])

    bus.add_message_handler(handle)
    await bus.request_name(f"org.mpris.MediaPlayer2.chromium.instance{pid}")

    def controls(enabled, title=None, artist=None, status=None):
        changes = {k: Variant("b", enabled) for k in ("CanPlay", "CanPause", "CanGoPrevious", "CanGoNext")}
        if status:
            changes["PlaybackStatus"] = Variant("s", status)
        if title is not None:
            changes["Metadata"] = Variant("a{sv}", {"xesam:title": Variant("s", title)})
            if artist:
                changes["Metadata"].value["xesam:artist"] = Variant("as", [artist])
        props.update(changes)
        bus.send(Message.new_signal(PATH, PROPS, "PropertiesChanged", "sa{sv}as", [PLAYER, changes, []]))

    return bus, controls


async def music(tv):
    env, stack = tv.env, tv.stack
    event, keys, expect = tv.event, tv.keys, tv.expect
    controls = {}
    for pid in (111, 222):
        bus, controls[pid] = await player(env["DBUS_SESSION_BUS_ADDRESS"], pid)
        stack.callback(bus.disconnect)

    async def focus(index):
        # Check actual mint focus in the widget, away from glyphs and text.
        def matches():
            ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "1228,170 604x118", "-"], env=env)
            rgb = ppm[-604 * 118 * 3:]
            selected = [i for i, x in enumerate((28, 425, 519))
                        if rgb[3*(31*604+x):3*(31*604+x)+3] == bytes.fromhex("83f7d1")]
            return selected == ([] if index is None else [index])
        await tv.wait_for(matches)

    prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0)
    if args.idle:
        prefs["saver"] = 1
    await event("snapshot", preferences=prefs, spotifyPid=0, active="spotify")
    await event("navigate", page="home")
    await event("active", active="", spotifyPid=222)

    def progress():
        # Only the widget's read-only progress rail. No seek target.
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", "1333,262 282x4", "-"], env=env)
        return ppm.count(bytes.fromhex("83f7d1"))

    await tv.wait_for(lambda: 240 < progress() < 440)
    playing = progress()
    await tv.wait_for(lambda: progress() > playing)
    controls[222](True, status="Paused")
    await asyncio.sleep(.4)
    paused = progress()
    await asyncio.sleep(1.4)
    assert paused and progress() == paused, "Paused progress drifted"
    controls[222](True, "Unknown duration", status="Playing")
    await tv.wait_for(lambda: not progress())
    await keys("Right", "Right", "Up", "Right")
    await focus(1)
    await keys("Return")
    await expect("spotify.control", {"pid": 222, "command": "playpause"})
    controls[222](False)
    await focus(0)
    await keys("Right")
    await focus(2)
    await event("active", spotifyPid=111)
    await focus(0)
    await keys("Right")
    await focus(1)
    if args.idle:
        # Keep the Wayland keyboard connected during the actual idle delay.
        wake = await asyncio.create_subprocess_exec(
            "wtype", "-s", "68000", "-k", "Return", "-s", "65", "-k", "Return", "-s", "150", env=env)
        try:
            await asyncio.sleep(62)
            await focus(None)
            assert await wake.wait() == 0
        finally:
            if wake.returncode is None:
                wake.terminate()
                await wake.wait()
    else:
        await event("saver")
        await focus(None)
        def saver_details():
            ppm = subprocess.check_output(["grim", "-t", "ppm", "-"], env=env)
            logo = ppm.count(bytes.fromhex("1ed760")) > 100
            title = ppm.count(bytes.fromhex("edf5ff")) > 100
            return logo, title

        await tv.wait_for(lambda: all(saver_details()))
        await event("preferences", preferences=dict(prefs, saverMusic=False))
        assert not any(saver_details()), "Music remained on the clock-only saver"
        controls[111](True, "Next track", "Private fixture")
        await asyncio.sleep(.4)
        assert not any(saver_details()), "Track change exposed the new title"
        await event("preferences", preferences=prefs)
        await tv.wait_for(lambda: all(saver_details()))
        controls[111](True, status="Paused")
        await tv.wait_for(lambda: not any(saver_details()))
        controls[111](True, status="Playing")
        await tv.wait_for(lambda: all(saver_details()))
        await keys("Return")
    await focus(1)
    # The dashboard deliberately consumes the wake burst.
    await asyncio.sleep(.4)
    assert not tv.calls.read_text(), "Wake activated the player"
    # A phone offer must own the screen and input, not a focused music
    # button underneath. Neither OK nor a new saver request may approve it.
    await event("photo", photo=dict(id="fixture", phase="offered", sender="Test", width=64, height=64))
    await event("saver")
    await focus(None)
    await keys("Return")
    assert not tv.calls.read_text()
    await keys("Escape")
    await expect("photo.close", {"id": "fixture"})
    await event("photo", photo=None)
    await focus(1)
    await keys("Return")
    await expect("spotify.control", {"pid": 111, "command": "playpause"})
    await keys("Left", "Return")
    await focus(None)  # Now Playing
    # Simulate the same player losing controls between tracks, with no artwork.
    # This tests the UI, not the capabilities Spotify reports for real ads.
    controls[111](True, "Before break")
    await keys("Right", "Return")
    await expect("spotify.control", {"pid": 111, "command": "next"})
    controls[111](False, "Break")
    await keys("Left", "Right", "Left")
    art = subprocess.check_output(["grim", "-t", "ppm", "-g", "390,484 148x148", "-"], env=env)
    assert art.count(bytes.fromhex("dfedff")) > 100, "Missing fallback headphones"
    await keys("Return")
    await expect("app.launch", {"id": "spotify"})
    # The mock launcher leaves Home visible. Restoring capabilities must
    # not turn Open Spotify into a skip on the next press.
    controls[111](True, "After break")
    await keys("Return")
    await expect("app.launch", {"id": "spotify"})
    await keys("Left", "Left", "Return")
    await expect("spotify.control", {"pid": 111, "command": "playpause"})
    # Chrome advertised both skips during an actual Spotify ad. If one
    # was selected, the transition itself must not send a command.
    for direction in ("Right", "Left"):
        await keys(direction)
        controls[111](True, "Advertisement")
        await keys("Return")
        await expect("spotify.control", {"pid": 111, "command": "playpause"})
        controls[111](True, "Resumed")
        await keys(direction, "Return")
        command = "next" if direction == "Right" else "previous"
        await expect("spotify.control", {"pid": 111, "command": command})
        await keys("Left" if direction == "Right" else "Right")
    # From Open, one step left must reach pause, never Next.
    controls[111](True, "Advertisement")
    await keys("Right", "Right", "Left", "Return")
    await expect("spotify.control", {"pid": 111, "command": "playpause"})
    await keys("Left", "Return")
    await expect("spotify.control", {"pid": 111, "command": "playpause"})
    # A song can have the same title.
    controls[111](True, "Advertisement", "Fixture artist")
    await keys("Right", "Return")
    await expect("spotify.control", {"pid": 111, "command": "next"})
    await event("active", spotifyPid=222)
    await focus(0)
    await tv.reconnect()
    await event("snapshot", preferences=prefs, spotifyPid=222, active="")
    await focus(None)
    await keys("Up")
    await focus(0)
    await event("active", spotifyPid=0)
    await focus(None)
    await keys("Return", "Return")
    await expect("app.launch", {"id": "jellyfin"})
    # Dock must keep its own selection. No player matches 333, so the
    # other two media sessions must never enable toggle or supply actions.
    await event("navigate", page="home")
    await event("snapshot", preferences=dict(prefs, homeLayout="dock"), spotifyPid=333)
    await keys("Right", "Up", "Right")
    await focus(2)
    await keys("Left")
    await focus(0)
    await keys("Return")
    await expect("app.launch", {"id": "spotify"})
    await event("active", spotifyPid=0)
    await keys("Return")
    await expect("app.launch", {"id": "youtube"})

    # Arriving music must not steal focus. Losing a focused playback
    # button must restore Listen (Classic) or YouTube (Dock), not tile 0.
    controls[111](True, "Über den Wolken – " * 8, "Österreichisches Rundfunkorchester", status="Paused")
    for layout, probe in (("classic", "550,600 12x12"), ("dock", "360,788 12x4")):
        def second_tile():
            ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", probe, "-"], env=env)
            return ppm.count(bytes.fromhex("83f7d1")) > 30

        for size in (80, 90, 100):
            settings = dict(prefs, homeLayout=layout, textSize=size, saver=0, wallpaper="aurora")
            await event("preferences", preferences=settings)
            await event("navigate", page="home")
            await keys("Left", "Right")
            await tv.wait_for(second_tile)
            await event("active", spotifyPid=111)
            await focus(None)
            assert second_tile(), (layout, size, "focus stolen")
            await keys("Up", "Right")
            await focus(1)
            assert not second_tile()
            await event("active", spotifyPid=0)
            await tv.wait_for(second_tile)
            assert not tv.calls.read_text(), "Widget focus change sent a command"
    print("Widget progress, restricted controls, fallback art, player changes, saver privacy/wake and reconnect passed")


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--idle", action="store_true", help="wait for a one-minute idle timeout instead of manual start")
args = parser.parse_args()
run(music)
