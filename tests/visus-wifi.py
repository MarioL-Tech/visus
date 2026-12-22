"""Private Wayland session with a fake adapter and a dummy stdin consumer."""
import asyncio
import shutil

from visus_wayland import DASHBOARD, run


async def wifi(tv):
    (tv.root / "light").mkdir()
    for name in ("Panel.qml", "Glyph.qml", "Appearance.qml", "SecretKeyboard.qml",
                 "SettingsBackdrop.qml", "light/network.jpg"):
        shutil.copyfile(DASHBOARD / name, tv.root / name)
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


run(wifi, replies=None)
