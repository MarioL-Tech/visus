"""A real held Escape in private Sway. Only a fictional watch and offline moods."""
import asyncio
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from visus_wayland import DASHBOARD, picks_layers, require_private, run, wait_for_dock


async def check(tv):
    assert "VISUS_PICKS_CLOCK" in tv.env
    socket, = tv.calls.parent.glob("sway-ipc.*.sock")
    for option, value in (("repeat_rate", "2"), ("repeat_delay", "350")):
        subprocess.run(["swaymsg", "-s", str(socket), "input", "*", option, value],
                       check=True, env=tv.env, stdout=subprocess.DEVNULL)
    tv.start("wtype", "-s", "60000")
    await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=False, wallpaper="solid",
                   textSize=100, saver=0, timeout=0), active="", spotifyPid=0, remoteEnabled=False)
    await wait_for_dock(tv)
    log = tv.calls.parent / "log"

    def painted(box, color, minimum):
        data = subprocess.check_output(["grim", "-t", "ppm", "-g", box, "-"], env=tv.env)
        return data.count(bytes.fromhex(color)) > minimum

    def card(index):
        data = subprocess.check_output(["grim", "-t", "ppm", "-g",
                                        f"{212 + index * 378},255 360x500", "-"], env=tv.env)
        return len(re.findall(rb"[\x82\x83][\xf6\xf7][\xd0\xd1]", data)) > 3800

    def details():
        return painted("705,305 890x360", "112139", 200000)

    ref = dict(id="same", revision=1)
    row = dict(ref, type="picks", position="center", focus=True, remainingMs=30000,
               components=[dict(id=f"film{i}", kind="recommendation", text=f"Paper Sky {i}",
                                reason="A comedy.") for i in range(4)])
    for offline in (False, True):
        if offline:
            await tv.keys("Down", "Down", "Right", "Right", "Return", "Return")
        else:
            await tv.event("overlay", layers=picks_layers(row))
        await tv.wait_for(lambda: card(0))
        await tv.keys("Right")

        async def open_second():
            await tv.wait_for(lambda: card(1) and not details())
            await tv.keys("Return")
            if not offline:
                await tv.expect("overlay.event", dict(ref, component="film1"))
            await tv.wait_for(details)

        await open_second()
        await tv.keys("Return")  # Ordinary OK also returns to this card.
        await open_second()
        # One physical-style press, not a series of forwarded Back taps.
        held = await asyncio.create_subprocess_exec(
            "wtype", "-s", "120", "-P", "Escape", "-s", "1150", "-p", "Escape", "-s", "100", env=tv.env)
        assert await held.wait() == 0
        marker = f"back-repeat {int(offline)} 1 0"
        await tv.wait_for(lambda: marker in log.read_text())
        dismiss = f"row-dismiss {int(offline)}"
        assert dismiss not in log.read_text() and not tv.calls.read_text(), "Held Back dismissed Picks"
        await tv.wait_for(lambda: card(1) and not details())
        await tv.keys("Right")
        await tv.wait_for(lambda: card(2))
        await tv.keys("Left")
        await open_second()
        await tv.keys("Escape")
        await tv.wait_for(lambda: card(1) and not details())
        assert dismiss not in log.read_text() and not tv.calls.read_text()
        await tv.keys("Escape")  # A separate Back on the row must still work.
        if offline:
            await tv.wait_for(lambda: painted("98,664 427x248", "83f7d1", 900))
            await tv.keys("Return", "Right")
            await open_second()
            await tv.keys("Home")
            await wait_for_dock(tv)
        else:
            await tv.expect("overlay.dismiss", ref)
            await tv.event("overlay", layers={"overlay": None})
        assert log.read_text().count(dismiss) == 1 and not tv.calls.read_text()
        print("Offline" if offline else "Watch", "held Back preserved #2, fresh Back dismissed once")

    home = dict(id="home", revision=1)
    await tv.event("overlay", layers=picks_layers(dict(row, **home)))
    await tv.wait_for(lambda: card(0))
    await tv.keys("Return")
    await tv.expect("overlay.event", dict(home, component="film0"))
    await tv.wait_for(details)
    await tv.keys("Home")
    await tv.expect("overlay.dismiss", home)
    assert not any(word in log.read_text() for word in ("TypeError", "ReferenceError", "Binding loop"))
    print("Home from Details passed")


# Observe the real Qt repeat flag and dismiss signal in the disposable
# dashboard. A compositor that sends only a tap cannot pass this check.
require_private()
with TemporaryDirectory() as directory:
    root = Path(directory)
    for line in (DASHBOARD.parent / "session.nix").read_text().splitlines():
        if line.strip().startswith("./dashboard/"):
            name = line.strip().removeprefix("./dashboard/")
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes((DASHBOARD / name).read_bytes())
    picks = root / "Picks.qml"
    source = picks.read_text().replace("signal dismissed()", """signal dismissed()
    onDismissed: console.log("row-dismiss", Number(cinematic))""")
    picks.write_text(source.replace("function keyPress(event) {", """function keyPress(event) {
        if (event.key === Qt.Key_Escape && event.isAutoRepeat)
            console.log("back-repeat", Number(cinematic), index, Number(details))"""))
    with patch("visus_wayland.DASHBOARD", root):
        run(check)
