"""Private dashboard and command stubs. Only dummy text enters these forms."""
import asyncio

from visus_wayland import run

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


async def settings(tv):
    # Keep one keyboard on the private seat across consecutive F12 presses.
    # Losing the last keyboard would cancel the confirmation on every key.
    tv.start("wtype", "-s", "90000")

    async def reject_picks(name):
        ref = dict(id=name, revision=1)
        layer = dict(ref, type="picks", position="center", focus=True, remainingMs=10000,
                     components=[dict(kind="recommendation", id="film", text="Fixture")])
        await tv.event("overlay", layers={"overlay": layer})
        await tv.expect("overlay.dismiss", ref)
        await tv.event("overlay", layers={})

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
    await tv.keys("Down", "Return")
    await asyncio.sleep(1.7)  # status refresh must not execute or reset actions
    assert not tv.calls.read_text()
    await tv.keys("Return")
    await tv.expect("ha.control", {"entity_id": "light.fixture", "command": "turn_on"})
    await tv.keys("Escape", "Return")
    await tv.expect("app.launch", {"id": "youtube"})

    await tv.event("snapshot", remoteEnabled=False, active="")
    await tv.event("smart-home")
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


run(settings, REPLIES)
