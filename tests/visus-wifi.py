"""Private Wayland session with a fake adapter and a dummy stdin consumer."""
import asyncio
from pathlib import Path
import re
import shutil
import subprocess
import sys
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
    property bool enabledRadio: true
    readonly property var adapter: ({name:"test0", scannerEnabled:false, networks:{values:[
        {name:"Unit", signalStrength:80, known:false, connected:false, security:WifiSecurityType.Wpa2Psk}
    ]}})
""" + source[end:]
    assert source.count('join.command = ["nmcli"') == 1
    source = source.replace("Networking.wifiEnabled =", "view.enabledRadio =")
    assert "Networking." not in source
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


async def join_order(tv):
    """Real keyboard burst, then injected interruptions before the stdin handoff."""
    tv.start("wtype", "-s", "90000")
    (tv.root / "light").mkdir()
    for name in ("Panel.qml", "Glyph.qml", "Appearance.qml", "SecretKeyboard.qml",
                 "SettingsBackdrop.qml", "light/network.jpg"):
        shutil.copyfile(DASHBOARD / name, tv.root / name)
    sink = tv.root / "consumer"
    sink.write_text("""#!/bin/sh
[ "$*" = "--wait 40 --ask device wifi connect Unit ifname test0 private yes" ] || exit 1
if IFS= read -r line; then
    if [ "$line" = q ] && ! IFS= read -r extra; then echo matched; else echo mismatch; fi
else
    echo withheld
fi >> calls
""")
    sink.chmod(0o700)
    # This fake network notifies even for a change immediately reversed.
    source = editor().replace('join.command = ["nmcli"', f'join.command = ["{sink}"')
    source = source.replace("    id: view\n", """    id: view
    property int trial: 0
    property int savedCalls: 0
    property var oldClient: null
    signal cover()
    property QtObject unit: QtObject {
        property string name: "Unit"
        property real signalStrength: 80
        property bool known: false
        property bool connected: false
        property bool stateChanging: false
        property int security: WifiSecurityType.Wpa2Psk
        function connect() { view.savedCalls++ }
        function disconnect() { view.savedCalls++ }
    }
    onJoinChanged: if (!join) {
        if (prompt || chosen || password.length) throw Error("Draft retained")
        console.log("fixture idle", trial)
    }
""")
    start = source.index("networks:{values:[") + len("networks:{values:[")
    source = source[:start] + "unit" + source[source.index("]}})", start):]
    source = source.replace("id: password\n", """id: password
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_X && view.join?.pending && readOnly) console.log("fixture frozen")
                }
""")
    source = source.replace("if (client.pending) view.reset(false)", """
                    console.log("fixture timeout", view.trial, client.pending ? 1 : 0)
                    if (client.pending) view.reset(false)""")
    source = source.replace("join.startup.start()", """
                trial++
                if (trial === 6 || trial === 9) join.command = ["/tmp/nonexistent-fixture-helper"]
                join.startup.start()""")
    # Leave trial 1 on the normal started path. For other cases hold the
    # handler after the real launch, before the existing write, until F6.
    source = source.replace("onStarted: {", """onStarted: {
                if (view.trial === 1 || view.trial === 10) deliver()
                else console.log("fixture ready", view.trial)
            }
            function deliver() {""")
    source = source.replace("Keys.priority: Keys.BeforeItem", """function inject() {
        const original = join
        if (!original || !original.pending || !password.readOnly) throw Error("Not locked")
        if (trial === 2) { unit.known = true; unit.known = false }
        if (trial === 3) cover()
        if (trial === 5) { confirm(); select(1) }
        if (trial === 7) {
            // Deliberately retain a timed-out object in this fixture only.
            // Neither old callback can alter the new, reviewed draft.
            oldClient.deliver()
            oldClient.exited(0, 0)
            if (join !== original || !join.pending || !password.length) throw Error("Stale callback")
        }
        if (trial === 8) password.text = "changed"
        original.deliver()
        if (trial === 3 && inControl) throw Error("Reclaimed focus")
        if (trial === 5) {
            original.deliver()
            if (original.startup.running || !busy) throw Error("Lost active child")
        }
    }
    Keys.priority: Keys.BeforeItem""")
    source = source.replace("if (event.key === Qt.Key_Home)", """
        if (event.key === Qt.Key_F7) {
            select(0); confirm()
            if (enabledRadio) throw Error("Radio did not turn off")
            select(0); confirm()
            if (!enabledRadio) throw Error("Radio did not turn on")
            unit.known = true
            select(1); confirm()
            unit.connected = true
            select(1); confirm()
            if (savedCalls !== 2 || busy) throw Error("Saved network control")
            unit.known = unit.connected = false
            unit.security = WifiSecurityType.Open
            select(1); confirm()
            return
        }
        if (event.key === Qt.Key_F6) {
            if (trial === 4) join.deliver()
            else inject()
            return
        }
        if (event.key === Qt.Key_Home)""")
    source = source.replace("client.destroy()", "if (view.trial === 6) view.oldClient = client; else client.destroy()")
    source = source.replace("if (review.needsKey) write", """
                        if (review.needsKey) console.log("fixture write", view.trial)
                        if (review.needsKey) write""")
    (tv.root / "Wireless.qml").write_text(source)
    (tv.root / "shell.qml").write_text("""import QtQuick
import Quickshell
ShellRoot {
    FloatingWindow {
        fullscreen: true; visible: true
        Item { id: other; Keys.onEscapePressed: panel.forceActiveFocus() }
        Wireless {
            id: panel; anchors.fill: parent; wifi: true; focus: true
            onCover: other.forceActiveFocus()
            Component.onCompleted: console.log("fixture loaded")
        }
    }
}
""")
    tv.start("qs", "--path", str(tv.root / "shell.qml"))
    log = tv.root / "log"

    async def marker(text):
        await tv.wait_for(lambda: ("fixture " + text) in log.read_text(errors="replace"))

    await marker("loaded")
    await asyncio.sleep(.5)
    await tv.keys("Down")
    expected = []
    for trial in range(1, 10):
        await tv.keys("Return", "q")
        if trial == 1:
            # One virtual keyboard burst; no injected start delay.
            proc = await asyncio.create_subprocess_exec(
                "wtype", "-P", "Return", "-p", "Return", "-P", "x", "-p", "x", env=tv.env)
            assert await proc.wait() == 0
        else:
            await tv.keys("Return")
            if trial in (6, 9):
                if trial == 6:
                    await tv.keys("Escape")
                # No started or exited is guaranteed for a missing program.
                await marker(f"idle {trial}")
                continue
            await marker(f"ready {trial}")
            if trial == 4:
                await tv.keys("Escape")
            if trial == 5:
                await tv.keys("Return", "Return")
            await tv.keys("F6")
        await marker(f"idle {trial}")
        if trial == 3:
            await tv.keys("Escape")  # restore focus from the mock covering item
        expected.append("matched" if trial in (1, 5, 7) else "withheld")
        assert (tv.root / "calls").read_text().splitlines() == expected, trial

    await tv.keys("F7")
    await marker("idle 10")
    assert (tv.root / "calls").read_text().splitlines() == expected + ["withheld"]
    messages = log.read_text(errors="replace")
    assert re.findall(r"fixture timeout (\d+) (\d)", messages) == [("6", "0"), ("9", "1")]
    assert re.findall(r"fixture write (\d+)", messages) == ["1", "5", "7"]
    assert not any(word in messages for word in ("TypeError", "ReferenceError", "Binding loop", "Error: "))
    print("Wi-Fi burst passed; pre-start character observed:", "fixture frozen" in messages)
    print("Injected rescan, focus, Back, duplicate, stale and missing start; mock radio, saved and open passed")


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


run(wifi, replies=None)
run(join_order, replies=None)
if sys.argv[1:] == ["--join"]:
    sys.exit(0)
run(accessory, replies=None)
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
