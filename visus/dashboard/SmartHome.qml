import QtQuick
import Quickshell.Io

FocusScope {
    id: view
    signal closed(bool goHome)
    readonly property bool promptActive: editing

    property var snapshot: ({ url: "", connected: false, message: "Checking…", entities: [] })
    property string notice: ""
    property bool editing: false
    property int keyboardField: -1
    property bool localKeyRequired: false
    required property bool coreOnline
    property bool rosterReady: false
    onCoreOnlineChanged: {
        if (!coreOnline) {
            rosterReady = false
            client.discard = true
        }
    }
    // A phone can attach a virtual keyboard for just one arrow or OK.
    // Close device menus when Home is hidden, not between those keys.
    readonly property bool canShowActions: coreOnline && Window.visibility !== Window.Hidden
    onCanShowActionsChanged: if (!canShowActions) selectedId = ""
    property bool forgetting: false
    readonly property bool inControl: coreOnline && visible && activeFocus && Window.active
    onInControlChanged: {
        if (inControl) return
        forgetting = false
        if (editing && (token.length || keyboardField === 1)) {
            token.clear()
            if (keyboardField === 1) {
                keyboardField = -1
                // Restore the field within this scope without taking
                // keyboard focus away from the covering application.
                token.focus = true
            }
            notice = "Setup interrupted. Enter the token again."
        }
    }
    property int field: 0
    property int room: 0
    property bool initialFocus: true
    property string selectedId: ""
    readonly property var rooms: ["All rooms", "Favorites"].concat(snapshot.entities.map(e => e.room).filter((r, i, a) => a.indexOf(r) === i))
    readonly property var entries: snapshot.entities.filter(e => room === 0 || (room === 1 ? e.favorite : e.room === rooms[room]))
    readonly property var device: snapshot.entities.find(e => e.entity_id === selectedId)
    readonly property var actions: device ? device.actions.concat([device.favorite ? "Remove favorite" : "Add favorite"]) : []

    function request(action, payload) {
        if (!coreOnline) return
        if (client.running) return
        client.discard = false
        client.action = action
        client.payload = payload ?? null
        client.stdinEnabled = !!client.payload
        client.command = ["visusctl", "ha." + action]
        client.running = true
    }
    function receive(line) {
        if (client.discard || !coreOnline) return
        let reply
        try { reply = JSON.parse(line) } catch (_) { notice = "Invalid Core response"; return }
        if (reply.error || !Array.isArray(reply.entities)) {
            notice = reply.error || "Cannot read Home Assistant status"
            return
        }
        const previous = entries[list.currentIndex - 2]?.entity_id
        const oldRoom = rooms[room]
        const oldDevice = device
        const oldUrl = snapshot.url
        const oldActions = JSON.stringify(actions)
        snapshot = reply
        rosterReady = true
        // Configured TVs start on room selection rather than credentials.
        // Later polls must not steal focus or open an action.
        if (initialFocus && reply.url && !editing) list.currentIndex = 1
        initialFocus = false
        if (room >= 2) room = Math.max(0, rooms.indexOf(oldRoom, 2))
        if (previous) {
            const index = entries.findIndex(e => e.entity_id === previous)
            list.currentIndex = index < 0 ? 1 : index + 2
        }
        if (selectedId && (!device || oldUrl !== reply.url || oldDevice?.name !== device.name ||
                oldDevice?.room !== device.room || oldDevice?.available !== device.available ||
                oldActions !== JSON.stringify(actions))) selectedId = ""
        if (client.action === "configure") finishEditing()
        notice = client.action === "control" ? "Command accepted" : ""
    }
    Process {
        id: client
        property bool discard: false
        property string action
        property var payload
        onStarted: {
            if (payload) {
                write(JSON.stringify(payload) + "\n")
                stdinEnabled = false
                payload = null
            }
        }
        stdout: SplitParser { onRead: line => view.receive(line) }
        onExited: (code, status) => {
            payload = null
            if ((code !== 0 || status !== 0) && !view.notice) view.notice = "Cannot reach Visus Core"
        }
    }
    Timer {
        interval: 1500; running: view.coreOnline && !view.editing; repeat: true; triggeredOnStart: true
        onTriggered: view.request("status")
    }
    function focusField(index) {
        field = Math.max(0, Math.min(snapshot.url ? 3 : 2, index))
        forgetting = false
        if (field === 0) address.forceActiveFocus()
        else if (field === 1) token.forceActiveFocus()
        else keys.forceActiveFocus()
    }
    function finishEditing() {
        keyboardField = -1
        token.clear()
        editing = false
        forgetting = false
        keys.forceActiveFocus()
    }
    function filter(delta) {
        room = (room + delta + rooms.length) % rooms.length
        list.currentIndex = 1
    }
    function choose(index) {
        if (index >= 2 && !rosterReady) return
        initialFocus = false
        if (client.running && client.action !== "status") return
        notice = ""
        list.currentIndex = index
        if (index === 0) {
            editing = true
            address.text = snapshot.url || "https://"
            focusField(0)
        } else if (index === 1) filter(1)
        else {
            selectedId = entries[index - 2]?.entity_id || ""
            choices.currentIndex = 0
        }
    }
    function activate(localKey = false) {
        if (!coreOnline) return
        if (client.running) { notice = "Please try again in a moment"; return }
        if (editing) {
            if (field < 2) {
                notice = ""
                keyboardField = field
                keys.forceActiveFocus()
                if (field === 0) addressBoard.query = address.text
            }
            else if (localKeyRequired && !localKey) notice = "Press F12 on the TV keyboard to confirm"
            else if (field === 2) {
                if (!token.text || !address.text) { notice = "Enter both address and token"; return }
                request("configure", {url: address.text.trim(), token: token.text.trim()})
                token.clear()
            } else if (inControl) {
                if (forgetting) {
                    forgetting = false
                    request("configure", {forget: true})
                } else forgetting = true
            }
        } else if (device) {
            const index = choices.currentIndex
            if (index < 0) return
            if (index === device.actions.length) request("favorite", {entity_id: selectedId})
            else request("control", {entity_id: selectedId, command: actions[index]})
            selectedId = ""
        } else choose(list.currentIndex)
    }
    function key(event) {
        initialFocus = false
        event.accepted = true
        const k = event.key
        if (k === Qt.Key_Home) { closed(true); return }
        if (keyboardField >= 0) {
            if (keyboardField === 0) addressBoard.keyPress(event)
            else tokenBoard.keyPress(event)
            return
        }
        if (editing && k === Qt.Key_F12 && !event.isAutoRepeat) { activate(true); return }
        if (k === Qt.Key_Back || k === Qt.Key_Escape || (k === Qt.Key_Backspace && !editing)) {
            if (editing) finishEditing()
            else if (device) selectedId = ""
            else closed(false)
        } else if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(k)) {
            if (!event.isAutoRepeat) activate()
        } else if (editing) {
            if (k === Qt.Key_Up || k === Qt.Key_Backtab) focusField(field - 1)
            else if (k === Qt.Key_Down || k === Qt.Key_Tab) focusField(field + 1)
            else event.accepted = false
        } else if (k === Qt.Key_Up || k === Qt.Key_Down) {
            const target = device ? choices : list
            if (k === Qt.Key_Up) target.decrementCurrentIndex()
            else target.incrementCurrentIndex()
        } else if (k === Qt.Key_Left || k === Qt.Key_Right) {
            if (device) {
                if (k === Qt.Key_Left) selectedId = ""
                else choices.incrementCurrentIndex()
            } else filter(k === Qt.Key_Left ? -1 : 1)
        }
    }
    Item { id: keys; focus: true; Keys.onPressed: event => view.key(event) }
    SettingsBackdrop { category: "network" }
    MouseArea { anchors.fill: parent }
    component Caption: Text {
        color: "#edf5ff"; font.pixelSize: Appearance.px(32)
        textFormat: Text.PlainText; elide: Text.ElideRight
    }
    Caption { x: 98; y: 74; text: "Smart Home"; font.pixelSize: Appearance.px(58); font.weight: Font.DemiBold }
    Caption {
        x: 100; y: 176; width: 1720; color: Appearance.muted
        text: view.editing ? "Home Assistant   ·   Use a trusted HTTPS server and a dedicated account" :
              view.device ? view.device.name + "   ·   " + (view.device.available ? view.device.state : "Unavailable") :
              view.snapshot.message + (view.snapshot.url ? "   ·   " + view.snapshot.url : "")
    }
    ListView {
        id: list
        visible: !view.editing && !view.device
        x: 80; y: 255; width: 1760; height: 630; clip: true; spacing: 16
        model: view.entries.length + 2
        delegate: Panel {
            required property int index
            readonly property var entry: view.entries[index - 2]
            width: list.width; height: 107; scale: 1
            highlighted: ListView.isCurrentItem
            Caption {
                x: 38; width: 970; anchors.verticalCenter: parent.verticalCenter; font.bold: true
                text: !index ? "Home Assistant settings" : index === 1 ? "‹   " + view.rooms[view.room] + "   ›" :
                      entry ? (entry.favorite ? "★  " : "") + entry.name : ""
            }
            Caption {
                x: 1020; width: 700; anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignRight
                text: !index ? "Server and access token" : index === 1 ? view.entries.length + " entities" :
                      entry ? entry.room + "   ·   " + (entry.available ? entry.state : "Unavailable") : ""
            }
            MouseArea { anchors.fill: parent; onClicked: view.choose(index) }
        }
    }
    ListView {
        id: choices
        visible: !!view.device
        x: 80; y: 255; width: 1760; height: 630; clip: true; spacing: 16
        model: view.actions.length
        delegate: Panel {
            required property int index
            width: choices.width; height: 107; scale: 1; highlighted: ListView.isCurrentItem
            Caption { x: 38; anchors.verticalCenter: parent.verticalCenter; text: view.actions[index] ?? "" }
            MouseArea { anchors.fill: parent; onClicked: { choices.currentIndex = index; view.activate() } }
        }
    }
    component Input: TextInput {
        x: 45; width: 1650; anchors.verticalCenter: parent.verticalCenter
        color: "white"; font.pixelSize: Appearance.px(38); clip: true; selectByMouse: true
        Keys.priority: Keys.BeforeItem
        Keys.onPressed: event => view.key(event)
    }
    Item {
        visible: view.editing && view.keyboardField < 0; x: 80; y: 246
        Caption { x: 30; text: "Server URL" }
        Panel {
            y: 50; width: 1760; height: 104; scale: 1; highlighted: view.field === 0
            Input { id: address; maximumLength: 512; onActiveFocusChanged: if (activeFocus) view.field = 0 }
        }
        Caption { x: 30; y: 182; text: "Long-lived access token   ·   Required each time you save" }
        Panel {
            y: 232; width: 1760; height: 104; scale: 1; highlighted: view.field === 1
            Input {
                id: token; maximumLength: 4096; echoMode: TextInput.Password; passwordMaskDelay: 0
                readOnly: !view.coreOnline
                inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                onActiveFocusChanged: if (activeFocus) view.field = 1
            }
        }
        Panel {
            y: 380; width: 1760; height: 104; scale: 1; highlighted: view.field === 2
            Caption {
                anchors.centerIn: parent
                text: view.localKeyRequired ? "Save and connect   ·   F12" : "Save and connect"
            }
            MouseArea { anchors.fill: parent; onClicked: { view.focusField(2); view.activate() } }
        }
        Panel {
            visible: !!view.snapshot.url; y: 510; width: 1760; height: 104; scale: 1; highlighted: view.field === 3
            Caption {
                anchors.centerIn: parent
                text: view.forgetting
                      ? "Press " + (view.localKeyRequired ? "F12" : "OK") + " again to forget credentials and favorites"
                      : (view.localKeyRequired ? "Forget server   ·   F12" : "Forget server")
            }
            MouseArea { anchors.fill: parent; onClicked: { if (view.field !== 3) view.focusField(3); view.activate() } }
        }
    }
    Caption {
        x: 100; y: 258; width: 1720; visible: view.keyboardField >= 0
        text: view.keyboardField === 0 ? "Server URL" : "Long-lived access token"
    }
    AddressKeyboard {
        id: addressBoard
        visible: view.keyboardField === 0
        onCancel: { view.keyboardField = -1; view.focusField(0) }
        onSubmit: text => {
            address.text = text
            view.keyboardField = -1
            view.focusField(0)
        }
    }
    SecretKeyboard {
        id: tokenBoard
        field: token
        visible: view.keyboardField === 1
        onFinished: { view.keyboardField = -1; view.focusField(1) }
    }
    Caption {
        x: 95; y: 937; width: 1720; color: Appearance.accent
        visible: view.keyboardField < 0
        text: !view.coreOnline ? "Waiting for Visus Core · Back to cancel" :
              view.notice || (view.editing && view.localKeyRequired ?
              "↑ ↓   Field      OK   Keyboard      F12 on TV keyboard   Confirm      Back   Cancel" :
              view.editing ? "↑ ↓   Field      OK   Keyboard or confirm      Back   Cancel" :
              view.device ? "↑ ↓   Action      OK   Apply      Back   Devices" :
              view.rooms.length > 1 ? "← →   Rooms" : "")
    }
}
