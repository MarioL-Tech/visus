"""Private Wayland session with a fake adapter and a dummy stdin consumer."""
import asyncio
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from unittest.mock import patch

from visus_wayland import DASHBOARD, run


def editor():
    # Keep the actual editor, its key handlers and join logic. No live
    # adapter, system bus or NetworkManager command is available to it.
    source = (DASHBOARD / "Wireless.qml").read_text()
    start = source.index("    readonly property var adapter:")
    end = source.index("    readonly property var entries:", start)
    source = source[:start] + """
    readonly property bool enabledRadio: true
    readonly property var adapter: ({name:"test0", scannerEnabled:false, networks:{values:[
        {name:"Unit", signalStrength:80, known:false, connected:false, security:WifiSecurityType.Wpa2Psk}
    ]}})
""" + source[end:]
    assert source.count('join.command = ["nmcli"') == 1
    return source


async def wifi(tv):
    # Keep one keyboard attached so closing each virtual key sender
    # does not look like the user leaving the settings panel.
    tv.start("wtype", "-s", "60000")
    (tv.root / "light").mkdir()
    for name in ("Panel.qml", "Glyph.qml", "Appearance.qml", "SecretKeyboard.qml",
                 "SettingsBackdrop.qml", "light/network.jpg"):
        shutil.copyfile(DASHBOARD / name, tv.root / name)
    source = editor()
    source = source.replace('join.command = ["nmcli"', f'join.command = ["{tv.root}/nmcli"')
    # Quickshell can update an existing network object during review.
    # Change one field at a time without ever touching a real adapter.
    source = source.rstrip().removesuffix("}") + """
    function checkRescan() {
        const network = entries[0]
        for (const [field, changed] of [["security", WifiSecurityType.Open],
                ["known", true], ["stateChanging", true], ["name", "Other"], ["adapter", "test1"]]) {
            const object = field === "adapter" ? adapter : network
            const key = field === "adapter" ? "name" : field
            const previous = object[key]
            select(1)
            if (!prompt || !needsKey) throw Error("No simulated password prompt")
            password.text = "fixture-only"
            object[key] = changed
            confirm()
            if (busy || prompt || password.length || chosen)
                throw Error("Stale Wi-Fi confirmation: " + field)
            object[key] = previous
        }
        list.currentIndex = 0
    }
}
"""
    (tv.root / "Wireless.qml").write_text(source)
    (tv.root / "nmcli").write_text("""#!/bin/sh
IFS= read -r line
# Simulate noisy helper output without echoing any entered text.
echo simulated-join-output
echo simulated-join-error >&2
if [ "$*" = "--wait 40 --ask device wifi connect Unit ifname test0 private yes" ] && [ "$line" = 'qqqqqq !' ]; then
    echo matched >> calls
else
    echo mismatch >> calls
fi
""")
    (tv.root / "shell.qml").write_text("""import QtQuick
import Quickshell
import Quickshell.Io
ShellRoot {
    FloatingWindow {
        fullscreen: true
        visible: true
        Wireless {
            anchors.fill: parent; wifi: true; focus: true
            Component.onCompleted: {
                checkRescan()
                ready.running = true
            }
        }
        Process { id: ready; command: ["/bin/sh", "-c", "echo ready > ready"] }
    }
}
""")
    tv.start("qs", "--path", str(tv.root / "shell.qml"))
    await tv.wait_for(lambda: (tv.root / "ready").exists())
    await asyncio.sleep(.5)
    await tv.keys("Down", "Return", "Down", "Return", "Escape")  # Clear a cancelled attempt.
    await tv.keys("Down", *(["Return"] * 6), "Down", "Down", "Down")
    await tv.keys("Right", "Return", "Left", "Return")  # space and symbol layer
    await tv.keys("Up", "Up", "Up", "Up", "Return")  # !
    await tv.keys("Down", "Down", "Down", "Down", *(["Right"] * 5), "Return")
    calls = tv.root / "calls"
    assert not calls.read_text(), "Done joined without confirmation"
    await tv.keys("Return")
    await tv.wait_for(lambda: calls.stat().st_size)
    assert calls.read_text().strip() == "matched", "Expected one dummy password on stdin only"
    log = (tv.root / "log").read_bytes()
    assert not any(value in log for value in (b"qqqqqq !", b"fixture-only", b"simulated-join-")), \
        "Wi-Fi input or helper output escaped into the session log"
    print("Wi-Fi rescan refusal, keyboard cancellation, spaces, symbols, separate confirmation and stdin passed")


async def navigation(tv):
    tv.start("wtype", "-s", "60000")
    def row(y):
        ppm = subprocess.check_output(["grim", "-t", "ppm", "-g", f"110,{y} 1650x8", "-"], env=tv.env)
        return ppm.count(bytes.fromhex("83f7d1")) > 1000

    await tv.event("snapshot", preferences=dict(homeLayout="dock", animations=False, wallpaper="solid", saver=0),
                   remoteEnabled=True, active="")
    await tv.event("navigate", page="settings")
    await tv.keys("Right", "Right", "Return")
    await tv.wait_for(lambda: row(206))  # Network → Wi-Fi
    await tv.keys("Return")
    await tv.wait_for(lambda: row(265))  # Radio row
    await tv.keys("Down", "Return", "Down", "Return", "Escape", "Escape")
    await tv.wait_for(lambda: row(388))  # Prompt cancelled, same network
    await tv.keys("Return", "Down", "Return")  # Interrupt a nonempty draft.
    await tv.wait_for(lambda: not row(388))
    await tv.event("active", active="mpv")
    await tv.event("active", active="")
    await tv.wait_for(lambda: row(388))
    await tv.keys("Return", "Escape")  # A fresh prompt still cancels.
    await tv.wait_for(lambda: row(388))
    await tv.keys("Escape")
    await tv.wait_for(lambda: row(206))  # Return to Network, not the Settings grid
    await tv.keys("Return")
    await tv.wait_for(lambda: row(265))
    await tv.keys("Escape", "Escape", "Return")
    await tv.wait_for(lambda: row(206))  # Same category in Settings
    assert not tv.calls.read_text(), "Back sent an unexpected command"
    await tv.keys("Return")
    await tv.wait_for(lambda: row(265))
    await tv.keys("Down", "Return", "Down", "Return", "Home", "Right", "Return")
    await tv.expect("app.launch", {"id": "youtube"})  # Second Dock pin, stub only.
    print("Network → Wi-Fi → masked editor → Back, category restoration and direct Home passed")


async def accessory(tv):
    for name in ("Panel.qml", "Glyph.qml", "Appearance.qml", "SecretKeyboard.qml",
                 "SettingsBackdrop.qml", "light/bluetooth.jpg"):
        (tv.root / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(DASHBOARD / name, tv.root / name)
    source = (DASHBOARD / "Wireless.qml").read_text()
    start = source.index("    readonly property var adapter:")
    end = source.index("    readonly property var entries:", start)
    source = source[:start] + """
    property int removals: 0
    readonly property bool enabledRadio: true
    readonly property var adapter: ({discovering:false, devices:{values:[
        {name:"Test headphones", address:"mock-first", paired:true, connected:false,
         dbusPath:"/fixture/one", forget: () => { view.removals++ }},
        {name:"Test speaker", address:"mock-speaker", paired:false, connected:false,
         dbusPath:"/fixture/speaker"}
    ]}})
""" + source[end:]
    helper = tv.root / "fixture-pair"
    helper.write_text("""#!/bin/sh
[ "$1" = /fixture/speaker ] || exit 1
echo 'confirm:Compare fixture codes'
IFS= read -r answer || exit 1
[ "$answer" = yes ] || exit 1
echo accepted >> calls
""")
    helper.chmod(0o700)
    assert source.count('["visus-pair",') == 1
    source = source.replace('["visus-pair",', f'["{helper}",').replace('["nmcli",', '["false",')
    (tv.root / "Wireless.qml").write_text(source)
    (tv.root / "shell.qml").write_text("""import QtQuick
import Quickshell
import Quickshell.Io
ShellRoot {
    FloatingWindow {
        fullscreen: true; visible: true
        Item {
            id: cover
            Keys.onEscapePressed: panel.forceActiveFocus()
        }
        Wireless {
            id: panel
            anchors.fill: parent; wifi: false; focus: true
            property bool interrupt: true
            onConfirmingPairChanged: if (confirmingPair && interrupt) {
                interrupt = false
                cover.forceActiveFocus()
                covered.running = true
            }
            Component.onCompleted: {
                const device = entries[0]
                for (const [field, changed] of [["address", "mock-second"], ["connected", true],
                        ["name", "Other"], ["dbusPath", "/fixture/two"], ["paired", false]]) {
                    const old = device[field]
                    select(1, true)
                    device[field] = changed
                    confirm()
                    if (removals || prompt) throw Error("Stale removal: " + field)
                    device[field] = old
                }
                ready.running = true
            }
            onRemovalsChanged: if (removals === 1) removed.running = true
        }
        Process { id: ready; command: ["/bin/sh", "-c", "echo ready > ready"] }
        Process { id: removed; command: ["/bin/sh", "-c", "echo removed >> calls"] }
        Process { id: covered; command: ["/bin/sh", "-c", "touch covered"] }
    }
}
""")
    tv.start("wtype", "-s", "60000")
    tv.start("qs", "--path", str(tv.root / "shell.qml"))
    await tv.wait_for(lambda: (tv.root / "ready").exists())
    await tv.keys("Right", "Escape")
    assert not (tv.root / "calls").read_text(), "Back removed an accessory"
    await tv.keys("Right", "Return")
    await tv.wait_for(lambda: (tv.root / "calls").stat().st_size)
    assert (tv.root / "calls").read_text().strip() == "removed"
    print("Bluetooth selection changes, cancellation and fresh removal passed")
    calls = tv.root / "calls"
    calls.write_text("")
    await tv.keys("Down", "Return", "Return")
    await tv.wait_for(lambda: (tv.root / "covered").exists())
    await tv.keys("Escape", "Return")
    assert not calls.read_text(), "Pairing confirmation survived focus loss"
    await tv.keys("Return", "Escape")
    assert not calls.read_text(), "Back approved pairing"
    await tv.keys("Return", "Return", "Return")
    await tv.wait_for(lambda: calls.stat().st_size)
    assert calls.read_text().strip() == "accepted"
    print("Bluetooth pairing interruption, Back and fresh code confirmation passed")


run(accessory, replies=None)
run(wifi, replies=None)
with tempfile.TemporaryDirectory() as directory:
    # Copy only packaged dashboard files, replacing the adapter before
    # starting the real loader. The fixture never needs a live system bus.
    root = Path(directory)
    module = (DASHBOARD.parent / "session.nix").read_text()
    for name in re.findall(r"^      \./dashboard/([\w./-]+)$", module, re.M):
        assert ".." not in Path(name).parts and not Path(name).is_absolute()
        if name != "Wireless.qml":
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DASHBOARD / name, root / name)
    (root / "Wireless.qml").write_text(editor().replace('join.command = ["nmcli"', 'join.command = ["false"'))
    with patch("visus_wayland.DASHBOARD", root):
        run(navigation, """
if [ "$1" = system.network ]; then
    echo '{"state":"connected","hostname":"tv.invalid","devices":[]}'
    exit 0
fi
""")
