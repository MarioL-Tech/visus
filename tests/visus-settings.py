"""Private dashboard and command stubs. Only dummy text enters these forms."""
import asyncio

from visus_wayland import run

REPLIES = """
case "$1" in
    ha.status) echo '{"entities":[],"url":""}'; exit 0 ;;
    ha.configure)
        # Compare stdin in memory. Persist only the result, never the input.
        IFS= read -r line
        if [ "$#" = 1 ] && [ "$line" = '{"url":"https://q","token":"Q"}' ]; then
            echo matched >> calls
        else
            echo mismatch >> calls
        fi
        echo '{"entities":[],"url":"https://q"}'
        exit 0 ;;
esac
"""


async def settings(tv):
    prefs = dict(homeLayout="classic", animations=False, wallpaper="solid", saver=0, timeout=0, textSize=100)
    await tv.event("snapshot", preferences=prefs, remoteEnabled=True, active="")
    await tv.keys("Up", "Right", "Right", "Right", "Right", "Return")
    await asyncio.sleep(.5)
    await tv.keys("Return", "Return")  # Settings, then URL keyboard
    await tv.keys("Return", "Return")  # Keep a single https:// prefix.
    await tv.keys("Down", "Down", "Return", "Down", "Down", *(["Right"] * 9), "Return")
    await tv.keys("Down", "Return", "Return", "Escape")  # Back clears dummy token
    await tv.keys("Return", "Down", "Down", "Down", "Return")  # Shift
    await tv.keys("Up", "Up", "Up", "Return")  # Uppercase dummy
    await tv.keys("F12", "Down", "Down", "Down", "Right", "Right", "Right", "Return")
    await tv.keys("Down", "Return", "Return")
    assert not tv.calls.read_text(), "A key reached a protected action before approval"
    await tv.keys("F12")
    await tv.wait_for(lambda: tv.calls.stat().st_size)
    assert tv.calls.read_text().strip() == "matched", "Expected one dummy payload on stdin only"
    print("Home Assistant address, masked token, cancel, Shift, Save guard and stdin passed")


run(settings, REPLIES)
