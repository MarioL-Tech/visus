import QtQuick
import Quickshell.Io
import Quickshell.Networking
import Quickshell.Bluetooth

FocusScope {
    id: view
    required property bool wifi
    signal closed(bool goHome)
    readonly property bool promptActive: !!prompt || confirmingPair

    readonly property var adapter: wifi
        ? Networking.devices.values.find(d => d.type === DeviceType.Wifi) ?? null
        : Bluetooth.defaultAdapter
    readonly property bool enabledRadio: !!adapter && (wifi ? Networking.wifiEnabled : adapter.enabled)
    readonly property var entries: !enabledRadio ? [] : wifi
        ? adapter.networks.values.filter(n => n.name && (n.signalStrength > 0 || n.connected))
        : adapter.devices.values
    property var scanning: null
    property string prompt: ""
    property string notice: ""
    property var chosen: null
    property var reviewedNetwork: null
    property var reviewedAccessory: null
    property string intent: ""
    property bool needsKey: false
    property bool typingPassword: false
    property bool confirmingPair: false
    readonly property bool busy: join.running || pairing.running
    readonly property bool inControl: visible && activeFocus && Window.active
    onInControlChanged: {
        if (!inControl && pairing.running) cancelPair()
        if (!inControl && prompt && !busy) {
            // Discard the draft without reclaiming focus from another app.
            reset(false)
            notice = "Selection cancelled. Select again."
        }
    }

    function cancelPair() {
        confirmingPair = false
        pairing.running = false
        notice = "Pairing cancelled"
    }

    function scan() {
        if (scanning && scanning !== adapter) stopScan()
        if (!enabledRadio || scanning) return
        scanning = adapter
        if (wifi) scanning.scannerEnabled = true
        else scanning.discovering = true
    }
    function stopScan() {
        if (!scanning) return
        if (wifi) scanning.scannerEnabled = false
        else scanning.discovering = false
        scanning = null
    }
    Component.onCompleted: scan()
    onEnabledRadioChanged: enabledRadio ? scan() : stopScan()
    Component.onDestruction: stopScan()

    function describe(entry) {
        if (wifi) {
            const status = entry.connected ? "Connected" : entry.stateChanging ? "Changing…" :
                           entry.known ? "Saved" : WifiSecurityType.toString(entry.security)
            return status + "   ·   " + Math.round(entry.signalStrength * 100) + "%"
        }
        if (entry.pairing) return "Pairing…"
        if (entry.connected) return "Connected"
        return entry.paired ? "Paired" : "Pair"
    }
    function reset(restoreFocus = true) {
        typingPassword = false
        password.clear()
        needsKey = false
        prompt = ""
        chosen = null
        reviewedNetwork = null
        reviewedAccessory = null
        intent = ""
        if (restoreFocus) view.forceActiveFocus()
        keys.focus = true
    }
    function select(index, forget = false) {
        if (!adapter || busy || prompt) return
        notice = ""
        list.currentIndex = index
        if (index === 0) {
            intent = enabledRadio ? "off" : "on"
            prompt = enabledRadio ? "Turn off " + title.text + "? This disconnects devices." : "Turn on " + title.text + "?"
            return
        }
        chosen = entries[index - 1]
        if (!chosen) return
        if (!wifi) {
            reviewedAccessory = { address: chosen.address, path: chosen.dbusPath, name: chosen.name,
                                  paired: chosen.paired, connected: chosen.connected }
        }
        if (forget && !wifi && chosen.paired) {
            intent = "forget"
            prompt = "Remove " + chosen.name + "  ·  " + chosen.address + "? You will need to pair again."
            return
        }
        intent = chosen.connected ? "disconnect" : wifi || chosen.paired ? "connect" : "pair"
        if (wifi) {
            if (chosen.stateChanging) return
            const secured = [WifiSecurityType.WpaPsk, WifiSecurityType.Wpa2Psk, WifiSecurityType.Sae].includes(chosen.security)
            if (!chosen.known && !secured && chosen.security !== WifiSecurityType.Open) {
                notice = "This security type needs an administrator to configure it."
                return
            }
            needsKey = !chosen.known && secured
            reviewedNetwork = { name: chosen.name, security: chosen.security, known: chosen.known,
                                adapter: adapter.name }
            prompt = (chosen.connected ? "Disconnect from " : "Join ") + chosen.name + "? SSH may be interrupted."
            if (needsKey) password.forceActiveFocus()
        } else {
            const verb = chosen.connected ? "Disconnect" : chosen.paired ? "Connect" : "Pair"
            prompt = verb + " " + chosen.name + "  ·  " + chosen.address + "?"
        }
    }
    function confirm() {
        if (busy) return
        const toggle = intent === "on" || intent === "off"
        // A scan can remove or reorder devices while the dialog is open.
        if (!adapter || (!toggle && (!chosen || !entries.includes(chosen)))) {
            reset()
            notice = "Device no longer available"
            return
        }
        if (toggle) {
            if (wifi) Networking.wifiEnabled = intent === "on"
            else adapter.enabled = intent === "on"
        } else if (!wifi && (!reviewedAccessory || chosen.address !== reviewedAccessory.address ||
                   chosen.dbusPath !== reviewedAccessory.path || chosen.name !== reviewedAccessory.name ||
                   chosen.paired !== reviewedAccessory.paired || chosen.connected !== reviewedAccessory.connected)) {
            reset()
            notice = "Accessory changed. Select again."
            return
        } else if (intent === "forget" && !wifi && chosen.paired) {
            chosen.forget()
        } else if (chosen.connected !== (intent === "disconnect")) {
            reset()
            notice = "Connection changed. Select again."
            return
        } else if (wifi) {
            // A rescan can update the same object while the user types.
            // Never reuse a password or confirmation for a changed network.
            if (!reviewedNetwork || chosen.stateChanging || chosen.name !== reviewedNetwork.name ||
                    chosen.security !== reviewedNetwork.security || chosen.known !== reviewedNetwork.known ||
                    adapter.name !== reviewedNetwork.adapter) {
                reset()
                notice = "Network changed. Select again."
                return
            }
            if (needsKey && !password.text.length) return
            if (chosen.connected) chosen.disconnect()
            else if (chosen.known) chosen.connect()
            else {
                // A private profile only needs NetworkManager's normal active-user
                // permissions. Send secrets on stdin, never in argv or a file.
                join.command = ["nmcli", "--wait", "40", "--ask", "device", "wifi", "connect",
                                chosen.name, "ifname", adapter.name, "private", "yes"]
                join.running = true
                return
            }
        } else if (chosen.connected) chosen.disconnect()
        else if (intent === "connect" && chosen.paired) chosen.connect()
        else if (intent === "pair" && !chosen.paired) {
            pairing.command = ["visus-pair", chosen.dbusPath]
            pairing.running = true
            notice = "Pairing… Back to cancel"
        }
        reset()
    }

    Process {
        id: join
        stdinEnabled: true
        onStarted: {
            if (view.needsKey) write(password.text + "\n")
            stdinEnabled = false
            view.reset()
            view.notice = "Joining network…"
        }
        onExited: (code, status) => {
            stdinEnabled = true
            view.notice = code === 0 && status === 0 ? "Connected" : "Could not join. Check the password and signal."
        }
    }
    Process {
        id: pairing
        stdinEnabled: true
        stdout: SplitParser {
            onRead: line => {
                if (!view.inControl || !pairing.running) return
                view.confirmingPair = line.startsWith("confirm:")
                view.notice = view.confirmingPair ? line.slice(8) + "  Enter: yes  ·  Back: cancel" : line
            }
        }
        onExited: (code, status) => {
            view.confirmingPair = false
            view.notice = code === 0 && status === 0 ? "Paired. Select the device to connect." : "Pairing cancelled or failed"
        }
    }
    Item {
        id: keys
        focus: true
    }
    Keys.priority: Keys.BeforeItem
    Keys.onPressed: event => {
        event.accepted = true
        if (event.key === Qt.Key_Home) { closed(true); return }
        if (typingPassword) {
            passwordBoard.keyPress(event)
            return
        }
        if ([Qt.Key_Back, Qt.Key_Backspace, Qt.Key_Escape].includes(event.key)) {
            if (prompt) reset()
            else if (pairing.running) cancelPair()
            else closed(false)
        } else if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(event.key)) {
            if (event.isAutoRepeat) return
            if (confirmingPair) {
                if (!inControl || !pairing.running) return
                confirmingPair = false
                pairing.write("yes\n")
                notice = "Pairing…"
            } else if (prompt) confirm()
            else select(list.currentIndex)
        } else if (!prompt && !busy) {
            if (!wifi && event.key === Qt.Key_Right && entries[list.currentIndex - 1]?.paired)
                select(list.currentIndex, true)
            else if (event.key === Qt.Key_Down || event.key === Qt.Key_Right) list.incrementCurrentIndex()
            if (event.key === Qt.Key_Up || event.key === Qt.Key_Left) list.decrementCurrentIndex()
        }
    }

    SettingsBackdrop { category: view.wifi ? "network" : "bluetooth" }
    MouseArea { anchors.fill: parent }
    component Caption: Text {
        color: "#edf5ff"
        font.pixelSize: Appearance.px(32)
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }
    Glyph { x: 98; y: 80; width: 75; name: view.wifi ? "network" : "bluetooth"; tint: Appearance.accent }
    Caption {
        id: title
        x: 206; y: 74; text: view.wifi ? "Wi-Fi" : "Bluetooth"
        font.pixelSize: Appearance.px(58); font.weight: Font.DemiBold
    }
    Caption {
        x: 100; y: 190; color: Appearance.muted
        text: !view.adapter ? "No adapter detected" : !view.enabledRadio ? "Radio is off" :
              !view.wifi && view.entries[list.currentIndex - 1]?.paired ? "→   Remove paired device" : ""
    }
    ListView {
        id: list
        x: 80; y: 265; width: 1760; height: 610; clip: true; spacing: 16
        model: view.entries.length + 1
        delegate: Panel {
            required property int index
            readonly property var entry: view.entries[index - 1]
            width: list.width; height: 107; scale: 1
            highlighted: ListView.isCurrentItem && !view.prompt
            Caption {
                x: 38; width: 1100; anchors.verticalCenter: parent.verticalCenter
                text: !index ? title.text : entry?.name || entry?.address || ""
                font.bold: true
            }
            Caption {
                x: 1150; width: 570; anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignRight
                text: !index ? !view.adapter ? "Unavailable" : view.enabledRadio ? "On" : "Off" :
                      entry ? view.describe(entry) : ""
            }
            MouseArea { anchors.fill: parent; onClicked: view.select(index) }
        }
    }
    Caption {
        x: 95; y: 937; width: 1720; color: Appearance.accent
        text: view.notice
    }
    Rectangle {
        anchors.fill: parent; color: "#cc030915"; visible: !!view.prompt
        MouseArea { anchors.fill: parent }
        Panel {
            visible: !view.typingPassword
            x: 220; y: 360; width: 1480; height: 360
            Caption { x: 56; y: 55; width: 1360; text: view.prompt; font.bold: true }
            TextInput {
                id: password
                visible: view.needsKey
                x: 56; y: 145; width: 1350; height: 70; color: "white"; font.pixelSize: Appearance.px(42)
                echoMode: TextInput.Password
                passwordMaskDelay: 0
                maximumLength: 64
                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                Keys.onDownPressed: event => {
                    if (event.isAutoRepeat || view.busy) return
                    view.typingPassword = true
                    keys.forceActiveFocus()
                }
                Keys.onEscapePressed: view.reset()
                Keys.onReturnPressed: event => { if (!event.isAutoRepeat) view.confirm() }
                Keys.onEnterPressed: event => { if (!event.isAutoRepeat) view.confirm() }
            }
            Caption {
                x: 56; y: 252; color: Appearance.accent
                text: (view.needsKey ? "↓   Password keyboard      " : "") + "OK   Confirm      Back   Cancel"
            }
        }
        Caption {
            visible: view.typingPassword
            x: 330; y: 220; width: 1260; font.bold: true
            text: "Wi-Fi password   ·   " + (view.chosen?.name ?? "")
        }
        SecretKeyboard {
            id: passwordBoard
            field: password
            extended: true
            visible: view.typingPassword
            onFinished: {
                view.typingPassword = false
                password.forceActiveFocus()
                password.cursorPosition = password.length
            }
        }
    }
}
