"""Private dashboard and command stubs. Only dummy text enters these forms."""
import asyncio
import json
import subprocess

from visus_wayland import picks_layers, run

REPLIES = """
case "$1" in
    system.setDisplay)
        echo "$1 $2" >> calls
        case "$2" in
            *auto*) echo '{"preview":"fake-mode","seconds":15,"resolution":"1920x1080","refreshRate":60,"scale":1}' ;;
            *) echo '{"resolution":"1920x1080","refreshRate":60,"scale":1,"saverMusic":false}' ;;
        esac
        exit 0 ;;
    system.display|system.cancelDisplay|system.confirmDisplay)
        echo "$1 $2" >> calls
        echo '{"output":"TV","canAuto":true,"resolution":"1920x1080","refreshRate":60,"scale":1,"saver":3,"saverMusic":true,"animations":false,"wallpaper":"solid"}'
        exit 0 ;;
    ha.status)
        if [ -f configured ]; then
            echo '{"url":"https://ha.invalid","message":"Connected","entities":[{"name":"Lamp","entity_id":"light.fixture","room":"Office","favorite":true,"available":true,"state":"off","actions":["turn_on"]}]}'
        else
            echo '{"entities":[],"url":""}'
        fi
        exit 0 ;;
    ha.control) IFS= read -r line; echo "ha.control $line" >> calls; exit 0 ;;
    ha.configure)
        # Compare stdin in memory. Persist only the result, never the input.
        IFS= read -r line
        if [ "$line" = '{"forget":true}' ]; then
            echo 'ha.configure {"forget":true}' >> calls
            echo '{"entities":[],"url":""}'
            exit 0
        fi
        if [ "$#" = 1 ] && [ "$line" = '{"url":"https://q","token":"QQQQQQQ"}' ]; then
            echo matched >> calls
        else
            echo mismatch >> calls
        fi
        echo '{"entities":[],"url":"https://q"}'
        exit 0 ;;
esac
"""


async def wait_for_rooms(tv):
    # Wait for the configured room selector, not merely the loader or
    # the subprocess writing a status reply.
    def focused():
        border = subprocess.check_output(
            ["grim", "-t", "ppm", "-g", "110,376 1650x8", "-"], env=tv.env)
        return border.count(bytes.fromhex("83f7d1")) > 1000
    await tv.wait_for(focused)


async def settings(tv):
    # This fixture exercises F12, never a system approval socket.
    helper = tv.calls.parent / "visus-ha-save-approval"
    helper.write_text("#!/bin/sh\nexit 1\n")
    helper.chmod(0o700)
    # Keep one keyboard on the private seat across consecutive F12 presses.
    # Losing the last keyboard would cancel the confirmation on every key.
    tv.start("wtype", "-s", "90000")

    async def reject_picks(name):
        ref = dict(id=name, revision=1)
        layer = dict(ref, type="picks", position="center", focus=True, remainingMs=10000,
                     components=[dict(kind="recommendation", id="film", text="Fixture")])
        await tv.event("overlay", layers=picks_layers(layer))
        await tv.expect("overlay.dismiss", ref)
        await tv.event("overlay", layers={"overlay": None})

    prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0, textSize=100)
    await tv.event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await tv.keys("Up", "Right", "Right", "Right", "Right", "Return")
    await asyncio.sleep(.5)
    await tv.keys("Return", "Return")  # Settings, then URL keyboard
    await reject_picks("address")
    await tv.keys("Return", "Return")  # Keep a single https:// prefix.
    await tv.keys("Down", "Down", "Return", "Down", "Down", *(["Right"] * 9), "Return")
    await tv.keys("Down", "Return", "Return", "Escape")  # Back clears dummy token
    # A connection loss after Done must not silently carry a token
    # into another Core session. Keep the address and selected row.
    await tv.keys("Return", "Return", "Down", "Down", "Down", "Right", "Right", "Right", "Return")
    await tv.keys("Down")
    await tv.reconnect()
    await tv.event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await tv.keys("F12")
    assert not tv.calls.read_text(), "Token crossed a Core watch interruption"
    await tv.keys("Up")
    # Leaving the TV surface interrupts both an active keyboard and a
    # draft waiting for Save. Neither token may be reused on return.
    for done in (False, True):
        await tv.keys("Return", "Return")
        if done:
            await tv.keys("Down", "Down", "Down", "Right", "Right", "Right", "Return")
        await tv.event("active", active="mpv")
        await tv.event("active", active="")
        await tv.keys("Down", "F12")
        assert not tv.calls.read_text(), "Covered token was saved"
        await tv.keys("Up")
    await tv.keys("Return", "Down", "Down", "Down", "Return")  # Shift
    await tv.keys("Up", "Up", "Up", *(["Return"] * 7))  # Distinct dummy for log checks.
    await reject_picks("masked-token")
    await tv.keys("F12", "Down", "Down", "Down", "Right", "Right", "Right", "Return")
    await tv.keys("Down", "Return", "Return")
    assert not tv.calls.read_text(), "A key reached a protected action before approval"
    await tv.keys("F12")
    await tv.wait_for(lambda: tv.calls.stat().st_size)
    assert tv.calls.read_text().strip() == "matched", "Expected one dummy payload on stdin only"
    log = (tv.calls.parent / "log").read_bytes()
    assert b"QQQQQQQ" not in log and b"https://q" not in log, "Setup input reached the session log"
    print("Home Assistant address, masked token, cancel, Shift, Save guard and stdin passed")
    tv.calls.write_text("")
    await tv.keys("Escape")
    (tv.calls.parent / "configured").touch()
    await tv.event("snapshot", preferences=dict(prefs, homeLayout="dock"), active="")
    await tv.event("navigate", page="home")
    await tv.keys("Right")
    await tv.event("smart-home")
    # Configured: one Down from the room selector opens the first device.
    await wait_for_rooms(tv)
    await tv.keys("Down", "Return")
    await asyncio.sleep(1.7)  # status refresh must not execute or reset actions
    assert not tv.calls.read_text()
    await tv.keys("Return")
    await tv.expect("ha.control", {"entity_id": "light.fixture", "command": "turn_on"})
    await tv.keys("Escape", "Return")
    await tv.expect("app.launch", {"id": "youtube"})

    await tv.event("snapshot", remoteEnabled=False, active="")
    await tv.event("smart-home")
    await wait_for_rooms(tv)
    await tv.keys("Up", "Return", "Down", "Down", "Down")
    await tv.reconnect()
    await tv.keys("Return", "Return")
    assert not tv.calls.read_text(), "Unconfirmed change during loss of Core status"
    await tv.event("snapshot", remoteEnabled=True, active="")
    await tv.keys("Return", "Return")
    assert not tv.calls.read_text(), "Old Smart Home form used stale approval settings"
    await tv.keys("F12")
    await tv.reconnect()
    await tv.keys("F12")
    assert not tv.calls.read_text(), "Forget server applied while disconnected"
    await tv.event("snapshot", remoteEnabled=True, active="")
    await tv.keys("F12")
    assert not tv.calls.read_text(), "Forget server stayed armed after reconnect"
    await tv.event("active", active="mpv")
    await tv.event("active", active="")
    await tv.keys("F12")
    assert not tv.calls.read_text(), "Forget server stayed armed after leaving the TV settings"
    await tv.keys("F12")
    await tv.expect("ha.configure", {"forget": True})
    await tv.keys("Escape")

    await tv.event("navigate", page="settings")
    await tv.keys("Right", "Return", "Escape", "Escape")  # Audio → Settings → Home
    await tv.event("navigate", page="settings")
    await tv.keys("Return", "Return")
    await tv.expect("volume.control", {"command": "down"})
    await tv.keys("Escape", "Down", "Down", "Right", "Escape")  # Leave from Power
    await tv.event("navigate", page="settings")
    await tv.keys("Return")
    await tv.expect("system.display", {})
    await tv.keys("Return")
    await tv.expect("system.setDisplay", {"mode": "auto"})
    await tv.reconnect()
    await tv.keys("Return")
    assert not tv.calls.read_text(), "Confirmed a preview offline"
    await tv.event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await tv.keys("Return")
    assert not tv.calls.read_text(), "Confirmed a preview from the previous watch"
    await tv.keys("Escape")
    await tv.expect("system.cancelDisplay", {"preview": "fake-mode"})
    for key, action in [("Escape", "cancelDisplay"), ("Return", "confirmDisplay")]:
        await tv.keys("Return")
        await tv.expect("system.setDisplay", {"mode": "auto"})
        await reject_picks(action)
        await tv.keys(key)
        await tv.expect("system." + action, {"preview": "fake-mode"})
    print("Picks rejected during setup keyboards and both display preview decisions")
    await tv.keys(*(["Down"] * 10), "Return")
    await tv.expect("system.setDisplay", {"saverMusic": False})
    await tv.keys("Escape")

    # Back on the HDMI submenu must choose its safe first row, not
    # execute the highlighted TV command or dismiss the parent menu.
    panel = dict(id="tv-menu", revision=1, type="ui", focus=True, remainingMs=20000,
                 components=[dict(kind="grid", id="buttons", items=["Back to menu", "Use Visus HDMI"])])
    await tv.event("overlay", layers=dict(overlay=panel, handset=["menu", "source"]))
    await tv.keys("Down", "Escape")
    await tv.expect("overlay.event", dict(id="tv-menu", revision=1, component="buttons", value=0))
    print("Configured Smart Home, Dock return, Settings memory, Power reset and HDMI Back passed")


async def rooms(tv):
    """Use only the private command stub, never an actual home automation server."""
    # Each press attaches and detaches its own virtual keyboard, like
    # phone input. This alone must not dismiss the device menu.
    root = tv.calls.parent
    lamp = dict(name="Lamp", entity_id="light.fixture", room="Office", favorite=True,
                available=True, state="off", actions=["Toggle"])
    plug = dict(lamp, name="Plug", room="Hall", entity_id="switch.fixture", favorite=False)

    async def publish(items, origin="rooms"):
        snapshot = dict(url=f"https://{origin}.invalid", connected=True,
                        message="Fixture", entities=items)
        draft = root / "next"
        draft.write_text(json.dumps(snapshot) + "\n")
        draft.replace(root / "rooms")
        await tv.wait_for(lambda: (root / "seen").exists() and
                          (root / "seen").read_text() == (root / "rooms").read_text())
        await asyncio.sleep(.2)

    await tv.event("snapshot", preferences=dict(animations=False, wallpaper="solid", saver=0),
                   active="", remoteEnabled=True)
    initial = asyncio.create_task(publish([lamp]))
    await tv.event("smart-home")
    await initial
    await wait_for_rooms(tv)
    await tv.keys("Down", "Return")
    await tv.reconnect()
    (root / "seen").unlink()
    await tv.event("snapshot", active="", remoteEnabled=True)
    await publish([lamp])
    await tv.keys("Return")
    assert not tv.calls.read_text(), "Core reconnect reused a device action"
    await publish([lamp], "replacement")
    await tv.keys("Return")
    assert not tv.calls.read_text(), "Replacement server inherited a device action"
    await tv.event("active", active="mpv")
    await tv.event("active", active="")
    await tv.keys("Return")
    assert not tv.calls.read_text(), "Covered action was still armed"
    await tv.keys("Escape")  # Back to the same device row, not another action.
    await tv.keys("Return")
    await publish([plug, lamp], "replacement")  # Reordering alone preserves the target.
    await tv.keys("Return")
    await tv.expect("ha.control", {"entity_id": lamp["entity_id"], "command": "Toggle"})

    # Filter by Favorites. A room/name change with the same ID and
    # identical verbs must not change what an outstanding OK means.
    await tv.keys("Right", "Down", "Return")
    moved = dict(lamp, name="New lamp", room="Studio")
    await publish([plug, moved], "replacement")
    await tv.keys("Return")
    assert not tv.calls.read_text(), "Room change left the old action armed"
    await tv.keys("Escape")
    await tv.keys("Return")
    await publish([plug, dict(moved, available=False, actions=[])], "replacement")
    await tv.keys("Return")
    assert not tv.calls.read_text(), "Unavailable device received an action"
    await tv.keys("Escape")
    await publish([plug, moved], "replacement")
    await tv.keys("Return", "Down", "Return")
    await tv.expect("ha.favorite", {"entity_id": lamp["entity_id"]})
    print("Room guard, reorder, Favorites, unavailable entity and fresh selection passed")


ROOM_REPLIES = """
case "$1" in
    ha.status)
        if [ -f rooms ]; then
            cp rooms seen
            cat seen
        else
            echo '{"error":"Not ready"}'
        fi
        exit 0 ;;
    ha.control|ha.favorite)
        IFS= read -r line
        echo "$1 $line" >> calls
        cat rooms
        exit 0 ;;
esac
"""


run(settings, REPLIES)
run(rooms, ROOM_REPLIES)
