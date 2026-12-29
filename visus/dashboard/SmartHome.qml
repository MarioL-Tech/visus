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
            if (lastToggle) {
                comparisonLost = true
                if (client?.toggle && client.sent) toggleReceipt = unknownToggle
            }
            if (client) client.discard = true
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
        cancelSaveHold()
        if (client?.action === "configure") client.discard = true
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

    // Keep the only draft in the two existing fields. Any edit (even
    // edit-and-restore) retires the attempt before it can reach stdin.
    readonly property bool reviewingSave: inControl && localKeyRequired && editing &&
        keyboardField < 0 && field === 2 && keys.activeFocus && token.length > 0 &&
        address.contentWidth > 0 && address.contentWidth <= address.width &&
        /^https:\/\/[a-zA-Z0-9.\[\]:-]+\/?$/.test(address.text)
    onReviewingSaveChanged: if (!reviewingSave) cancelSaveHold()
    // One helper object owns this review, including the original deadlines.
    // Process.running alone does not cover the interval before started.
    property var saveHold: null
    function cancelSaveHold() {
        const hold = saveHold
        if (!hold) return
        saveHold = null
        if (client?.approval === hold && client.waiting) release(client)
        notice = ""
        if (hold.running) hold.running = false
        hold.destroy()
    }
    function startSaveHold() {
        if (saveHold || client || !inControl) return
        if (!reviewingSave) {
            notice = "Check the full HTTPS address. For a long address use local F12."
            return
        }
        notice = "Release OK and wait for the G20S prompt…"
        const hold = approvalClient.createObject(view)
        saveHold = hold
        hold.requestedAt = Date.now()
        hold.startup.start()
        hold.running = true
    }
    Component {
        id: approvalClient
        Process {
            id: hold
            command: ["visus-ha-save-approval"]
            stdinEnabled: true
            property double requestedAt: 0
            property double readyAt: 0
            property bool prompt: false
            property bool approved: false
            readonly property string hint: "Check the server. Hold G20S OK for 2–6 seconds, then release to save.   Back   Cancel"
            readonly property bool showing: footer.visible && !footer.truncated && footer.text === hint
            onShowingChanged: if (readyAt && !showing && view.saveHold === hold) view.cancelSaveHold()

            function current() {
                const now = Date.now()
                const elapsed = now - readyAt
                return view.saveHold === hold && view.reviewingSave && readyAt > 0 && showing &&
                    now - requestedAt < 17000 && deadline.running && elapsed >= 2000 && elapsed < deadline.interval
            }
            function refuse() {
                if (view.saveHold !== hold) return
                view.cancelSaveHold()
                view.notice = "No confirmation. OK to retry, F12 to save, or Back to cancel."
            }
            // Failed exec may emit neither started nor exited. Readiness
            // still has to reach the original two-second arming window.
            property Timer startup: Timer {
                interval: 2000
                onTriggered: if (!hold.readyAt) hold.refuse()
            }
            property Timer deadline: Timer { interval: 15000; onTriggered: hold.refuse() }
            property FrameAnimation present: FrameAnimation {
                property int frames: 0
                running: view.saveHold === hold && hold.prompt && !hold.readyAt
                onTriggered: {
                    // An intervening update opportunity, not proof of visibility.
                    if (view.saveHold !== hold || hold.readyAt || ++frames < 2) return
                    const now = Date.now()
                    if (!view.reviewingSave || !hold.showing || !hold.running ||
                            now < hold.requestedAt || now - hold.requestedAt >= 2000) {
                        hold.refuse()
                        return
                    }
                    hold.startup.stop()
                    hold.readyAt = now
                    hold.deadline.start()
                    // Only readiness travels to the receiver, never the draft.
                    hold.write("A")
                    hold.stdinEnabled = false
                }
            }
            stdout: SplitParser {
                onRead: line => {
                    if (view.saveHold !== hold) return
                    if (!view.reviewingSave || line !== "ready" || hold.prompt) { hold.refuse(); return }
                    view.notice = hold.hint
                    hold.prompt = true
                }
            }
            onExited: (code, status) => {
                if (view.saveHold !== hold || approved) return
                if (code !== 0 || status !== 0 || view.client || !current()) {
                    refuse()
                    return
                }
                approved = true
                view.request("configure", null, hold)
            }
        }
    }

    // The last Toggle belongs to this visit, not to the highlighted row.
    // A receipt and a later cache observation are independent evidence.
    property var lastToggle: null
    property string toggleReceipt: ""
    property string reportedState: ""
    property bool comparisonLost: false
    readonly property string unknownToggle: "Result unknown · Check the device"

    function observeToggle(reply) {
        const original = lastToggle
        if (!original || comparisonLost) return
        const matches = reply.entities.filter(e => e?.entity_id === original.id)
        const row = matches[0]
        if (reply.connected !== true || reply.url !== original.url || matches.length !== 1 ||
                row.available !== true || row.name !== original.name || row.room !== original.room ||
                !Array.isArray(row.actions) || !row.actions.includes("Toggle") ||
                !["on", "off"].includes(row.state)) {
            comparisonLost = true
            return
        }
        reportedState = row.state
    }

    property var client: null
    function release(call, normal = false) {
        if (client !== call) return
        const received = normal && !call.discard && call.replies === 1 && call.hasSnapshot
        if (call.toggle) {
            toggleReceipt = !call.sent ? "Not sent" : received ? "Command accepted" : unknownToggle
        } else if (lastToggle && call.action === "status" && !received) {
            comparisonLost = true
        }
        client = null
        call.payload = null
        call.destroy()
    }
    function request(action, payload, approval = null) {
        if (!coreOnline || client || saveHold !== approval) return
        const call = coreClient.createObject(view)
        call.action = action
        call.payload = payload ?? null
        if (action === "control" && payload.command === "Toggle" &&
                /^(light|switch)\./.test(payload.entity_id) && device?.entity_id === payload.entity_id) {
            call.toggle = true
            lastToggle = { id: payload.entity_id, name: device.name, room: device.room,
                url: snapshot.url, before: ["on", "off"].includes(device.state) ? device.state : "unknown" }
            comparisonLost = snapshot.connected !== true || !device.available ||
                !["on", "off"].includes(device.state)
            reportedState = ""
            toggleReceipt = "Sending…"
            notice = ""
        }
        call.approval = approval
        call.stdinEnabled = !!approval || !!call.payload
        call.command = ["visusctl", "ha." + action]
        client = call
        call.startup.start()
        call.running = true
    }
    function receive(call, line) {
        if (client !== call || !call.sent || call.discard || !coreOnline) return
        call.replies++
        let reply
        try { reply = JSON.parse(line) } catch (_) {
            if (!call.toggle) notice = "Invalid Core response"
            return
        }
        if (reply?.error || !Array.isArray(reply?.entities)) {
            if (!call.toggle) notice = reply?.error || "Cannot read Home Assistant status"
            return
        }
        call.hasSnapshot = typeof reply.connected === "boolean" && typeof reply.url === "string" &&
            typeof reply.message === "string" && !("error" in reply)
        if (call.toggle && reply.url !== lastToggle.url) {
            comparisonLost = true
            call.hasSnapshot = false
        }
        if (call.toggle && !call.hasSnapshot) return
        observeToggle(reply)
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
        if (call.action === "configure") finishEditing()
        notice = call.action === "control" && !call.toggle ? "Command accepted" : ""
    }
    Component {
        id: coreClient
        Process {
            id: call
            property bool discard: false
            property bool waiting: true
            property bool sent: false
            property bool toggle: false
            property int replies: 0
            property bool hasSnapshot: false
            property string action
            property var payload: null
            property var approval: null
            property Timer startup: Timer {
                interval: 5000
                onTriggered: {
                    if (view.client !== call || !call.waiting) return
                    if (call.approval) call.approval.refuse()
                    else {
                        view.release(call)
                        if (!call.discard) view.notice = "Start not confirmed. Check Visus Core."
                    }
                }
            }
            onStarted: {
                if (view.client !== call || !waiting) return
                startup.stop()
                if (approval && (discard || !approval.approved || !approval.current())) {
                    approval.refuse()
                    return
                }
                if (discard || !view.coreOnline) { view.release(call); return }
                waiting = false
                if (approval) {
                    // Spend only this approval, once, at the original fields.
                    write(JSON.stringify({url: address.text, token: token.text.trim()}) + "\n")
                    stdinEnabled = false
                    view.cancelSaveHold()
                    token.clear()
                } else if (payload) {
                    write(JSON.stringify(payload) + "\n")
                    stdinEnabled = false
                    payload = null
                }
                sent = true
            }
            stdout: SplitParser { onRead: line => view.receive(call, line) }
            onExited: (code, status) => {
                if (view.client !== call) return
                if (waiting && approval) { approval.refuse(); return }
                if (!toggle && !discard && (code !== 0 || status !== 0) && !view.notice)
                    view.notice = "Cannot reach Visus Core"
                view.release(call, code === 0 && status === 0)
            }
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
    function draftChanged() {
        cancelSaveHold()
        if (client?.action === "configure" && client.sent) client.discard = true
    }
    function finishEditing() {
        draftChanged()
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
        if (client && client.action !== "status") return
        notice = ""
        list.currentIndex = index
        if (index === 0) {
            if (client) release(client) // A previous status cannot replace the form.
            lastToggle = null // Setup can replace the account even at the same address.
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
        if (client) {
            if (!saveHold && !client.toggle)
                notice = lastToggle ? "Request in progress" : "Please try again in a moment"
            return
        }
        if (editing) {
            if (field < 2) {
                notice = ""
                keyboardField = field
                keys.forceActiveFocus()
                if (field === 0) addressBoard.query = address.text
            }
            else if (field === 2) {
                if (!token.text || !address.text) { notice = "Enter both address and token"; return }
                if (localKeyRequired && !localKey) { startSaveHold(); return }
                cancelSaveHold()
                request("configure", {url: address.text.trim(), token: token.text.trim()})
                token.clear()
            } else if (localKeyRequired && !localKey) {
                notice = "Press F12 on the TV keyboard to confirm"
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
        if (k === Qt.Key_Home) { cancelSaveHold(); closed(true); return }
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
        x: 610; y: 96; width: 1200; color: Appearance.muted
        visible: !!view.device?.actions?.includes("Toggle")
        text: visible ? view.selectedId + "   ·   " + (view.device?.room ?? "") : ""
        elide: Text.ElideMiddle
    }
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
            Input {
                id: address; maximumLength: 512
                onTextChanged: view.draftChanged()
                onActiveFocusChanged: if (activeFocus) view.field = 0
            }
        }
        Caption { x: 30; y: 182; text: "Long-lived access token   ·   Required each time you save" }
        Panel {
            y: 232; width: 1760; height: 104; scale: 1; highlighted: view.field === 1
            Input {
                id: token; maximumLength: 4096; echoMode: TextInput.Password; passwordMaskDelay: 0
                onTextChanged: view.draftChanged()
                readOnly: !view.coreOnline
                inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                onActiveFocusChanged: if (activeFocus) view.field = 1
            }
        }
        Panel {
            y: 380; width: 1760; height: 104; scale: 1; highlighted: view.field === 2
            Caption {
                anchors.centerIn: parent
                text: view.localKeyRequired ? "Save and connect   ·   OK for G20S confirmation or local F12" : "Save and connect"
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
    Item {
        id: toggleResult
        visible: !!view.lastToggle && !view.editing
        x: 95; y: 896; width: 1720; height: 94
        Caption {
            id: toggleId
            width: 800; elide: Text.ElideMiddle; font.bold: true
            text: "Last Toggle   ·   " + (view.lastToggle?.id ?? "")
        }
        Caption {
            id: toggleName
            x: 820; width: 450
            text: view.lastToggle?.name ?? ""
        }
        Caption {
            id: toggleRoom
            x: 1290; width: 430
            text: view.lastToggle?.room ?? ""
        }
        Caption {
            id: toggleOutcome
            y: 46; width: parent.width; font.pixelSize: Appearance.px(30)
            text: view.toggleReceipt + "    ·    Before: " + (view.lastToggle?.before ?? "") +
                  "    ·    " + (view.comparisonLost ? "Comparison interrupted" :
                      view.reportedState ? "HA reports: " + view.reportedState : "Awaiting report")
        }
    }
    Caption {
        id: footer
        x: 95; y: toggleResult.visible ? 997 : 937; width: 1720; color: Appearance.accent
        visible: view.keyboardField < 0
        text: !view.coreOnline ? "Waiting for Visus Core · Back to cancel" :
              view.notice || (view.editing && view.localKeyRequired && view.field === 3 ?
              "F12 on TV keyboard   Confirm Forget      Back   Cancel" :
              view.editing && view.localKeyRequired ?
              "↑ ↓   Field      OK   Keyboard or request Save      F12 on TV keyboard   Confirm      Back   Cancel" :
              view.editing ? "↑ ↓   Field      OK   Keyboard or confirm      Back   Cancel" :
              view.device ? "↑ ↓   Action      OK   Apply      Back   Devices" :
              view.rooms.length > 1 ? "← →   Rooms" : "")
    }
}
