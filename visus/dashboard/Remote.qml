import QtQuick
import Quickshell.Io

FocusScope {
    id: view
    signal closed(bool goHome)
    readonly property bool promptActive: !!qr || confirm || managing
    property bool managing: false
    property int selected: 0
    property string qr: ""
    // Each check gets its own identity, even when its image looks the same.
    property var connectionCheck: null
    readonly property bool checking: !!connectionCheck
    readonly property string currentOrigin: status.origin ?? ""
    onConnectionCheckChanged: cancelHold()
    onCurrentOriginChanged: {
        if (client.requestedCheck) client.discard = true
        if (checking) {
            connectionCheck = null
            qr = ""
            notice = ""
        }
    }
    property bool confirm: false
    property string notice: ""
    property var status: ({ origin: "", count: 0, remaining: 0 })
    required property bool coreOnline
    // Never redisplay a pairing image after another app covers Home.
    // A reply may still be in flight when the dashboard reappears.
    readonly property bool covered: Window.visibility === Window.Hidden
    onCoveredChanged: {
        if (!covered) return
        qr = ""
        connectionCheck = null
        if (client.imageRequest) client.discard = true
    }
    onCoreOnlineChanged: {
        if (coreOnline) {
            request("status")
        } else {
            // Never carry a code, device selection or local approval
            // into a new watch session. Ignore late replies too.
            client.discard = true
            qr = ""
            connectionCheck = null
            managing = false
            confirm = false
            status = { origin: "", count: 0, remaining: 0 }
            notice = ""
        }
    }

    // OK can request a check. Only a fresh receiver hold on the
    // pairing-specific socket can complete it while this QR has focus.
    readonly property bool inControl: coreOnline && visible && activeFocus && Window.active
    onInControlChanged: if (!inControl) confirm = false
    readonly property bool canApprove: inControl && !covered && selected === 0 && checking &&
        !!qr && !!currentOrigin && connectionCheck.origin === currentOrigin && !client.running
    property Process approval: null
    property bool retry: false
    onCanApproveChanged: if (!canApprove) cancelHold()
    function cancelHold() {
        const attempt = approval
        approval = null
        retry = false
        if (attempt) {
            attempt.startup.stop()
            attempt.running = false
            attempt.destroy()
        }
    }
    Component {
        id: phoneCheck
        Process {
            id: hold
            property var review
            property bool launched: false
            property bool ready: false
            command: ["visus-phone-approval"]

            function current() {
                return view.approval === hold && view.canApprove && view.connectionCheck === review
            }
            function finish(accepted) {
                if (!current()) return
                view.cancelHold()
                if (accepted) view.request("pair")
                else view.retry = true
            }

            // A failed exec may never emit exited. Once started, leave
            // readiness and the physical hold to the receiver.
            property Timer startup: Timer {
                interval: 5000
                onTriggered: if (!hold.launched) hold.finish(false)
            }
            onStarted: {
                if (!current()) return
                launched = true
                startup.stop()
            }
            stdout: SplitParser {
                onRead: line => {
                    if (line === "ready" && hold.launched && hold.current()) hold.ready = true
                }
            }
            onExited: (code, status) => finish(ready && code === 0 && status === 0)
        }
    }

    function request(action, data = {}) {
        if (!coreOnline || client.running) return
        client.discard = false
        client.imageRequest = action === "pair" || action === "check"
        client.requestedCheck = action === "check" ? {origin: currentOrigin} : null
        client.command = ["visusctl", "remote." + action, JSON.stringify(data)]
        client.running = true
    }
    function select(index, localKey = false) {
        if (index !== 3 && client.running) { notice = "Please try again in a moment"; return }
        if (index === 1) {
            if (qr || !status.devices?.length) return
            confirm = false
            notice = ""
            managing = true
            return
        }
        if (index === 0 && !status.origin) { notice = "Private HTTPS is not ready"; return }
        if (index === 0 && !localKey) {
            if (!qr) {
                notice = ""
                request("check")
            } else if (canApprove && !approval) {
                notice = ""
                const attempt = phoneCheck.createObject(view)
                if (!attempt) { retry = true; return }
                retry = false
                attempt.review = connectionCheck
                approval = attempt
                attempt.startup.start()
                attempt.running = true
            }
            return
        }
        if (!localKey && index !== 3) {
            notice = "Press F12 on the TV keyboard to confirm"
            return
        }
        notice = ""
        if (index === 0 && status.origin) {
            cancelHold()
            confirm = false
            request("pair")
        } else if (index === 2 && status.count) {
            if (confirm) { request("revoke"); qr = "" }
            confirm = !confirm
        } else if (index === 3) closed(false)
    }
    Process {
        id: client
        property bool discard: false
        property bool imageRequest: false
        property var requestedCheck: null
        stdout: StdioCollector {
            onStreamFinished: {
                if (client.discard || !view.coreOnline) return
                try {
                    const reply = JSON.parse(text)
                    if (reply.error) { view.notice = reply.error; return }
                    if (reply.image) {
                        if (reply.check && !client.requestedCheck) return
                        view.connectionCheck = reply.check ? client.requestedCheck : null
                        view.qr = reply.image
                        if (!view.checking) view.status = Object.assign({}, view.status, { remaining: 90 })
                    }
                    else {
                        if (reply.count > view.status.count && view.qr) view.notice = "Device paired"
                        else if (reply.count < view.status.count) view.notice = "Device access revoked"
                        else if (view.qr && !reply.remaining) view.notice = "Code expired · press OK to start again"
                        view.status = reply
                        if (!reply.remaining) {
                            view.connectionCheck = null
                            view.qr = ""
                        }
                    }
                } catch (_) { view.notice = "Remote unavailable" }
            }
        }
    }
    // Keep the command client free for F12 once HTTPS is ready. Only poll
    // while waiting for the listener or counting down a displayed code.
    Component.onCompleted: request("status")
    Timer {
        interval: 1000; repeat: true
        running: view.coreOnline && !view.managing && ((!!view.qr && !view.checking) || !view.status.origin)
        onTriggered: view.request("status")
    }
    Keys.onPressed: event => {
        event.accepted = true
        if (event.key === Qt.Key_Home) { cancelHold(); closed(true) }
        else if (managing) {
            if (!event.isAutoRepeat) access.press(event.key)
        }
        else if (event.key === Qt.Key_F12 && !event.isAutoRepeat && inControl) select(selected, true)
        else if ([Qt.Key_Escape,Qt.Key_Back,Qt.Key_Backspace].includes(event.key)) {
            if (checking && qr) { connectionCheck = null; qr = ""; notice = "" }
            else if (confirm) confirm = false
            else closed(false)
        } else if ([Qt.Key_Return,Qt.Key_Select,Qt.Key_Enter].includes(event.key)) {
            if (!event.isAutoRepeat) select(selected)
        } else {
            confirm = false
            if (event.key === Qt.Key_Up || event.key === Qt.Key_Left) selected = Math.max(0,selected-1)
            if (event.key === Qt.Key_Down || event.key === Qt.Key_Right) selected = Math.min(3,selected+1)
        }
    }
    SettingsBackdrop { category: "remote" }
    MouseArea { anchors.fill: parent }
    Text { x: 100; y: 80; text: "Visus Remote"; font.pixelSize: Appearance.px(64); font.bold: true; color: "white" }
    Text {
        x: 100; y: 210; width: 1720; font.pixelSize: Appearance.px(31); color: "#bbd6ed"; wrapMode: Text.Wrap
        text: !view.coreOnline ? "" :
              view.status.origin ? view.status.origin + "    ·    Paired devices: " + view.status.count +
              "\nOnly pair trusted devices. They can control apps and smart home devices."
              : view.status.issue ? view.status.issue
              : view.status.configured ? "Waiting for private HTTPS. Check the TV network, address and certificate in /etc/visus/remote.json."
              : "Phone access is off. Set up private HTTPS in /etc/visus/remote.json first."
    }
    Column {
        x: 100; y: 350; spacing: 20
        Repeater {
            model: ["Pair phone", "Paired devices", view.confirm ? "Confirm: revoke all devices" : "Revoke all devices", "Back"]
            Panel {
                required property string modelData
                required property int index
                width: 800; height: 115
                highlighted: index === view.selected
                enabled: index === 3 || (index === 0 ? !!view.status.origin :
                         index === 1 ? !view.qr && !!view.status.devices?.length : view.status.count > 0)
                opacity: enabled ? 1 : .45
                Text { anchors.centerIn: parent; text: modelData; color: "white"; font.pixelSize: Appearance.px(36) }
                MouseArea { anchors.fill: parent; onClicked: { view.selected = index; view.select(index) } }
            }
        }
    }
    Image { x: 1100; y: 320; width: 570; height: 570; source: view.qr; cache: false; smooth: false }
    Column {
        x: 1040; y: 355; spacing: 35; visible: !view.qr && !!view.status.origin
        Repeater {
            model: ["1   Use the same home Wi-Fi. Press OK to check the connection.",
                    "2   Stop at certificate warnings. The phone must trust the TV certificate.",
                    "3   Press OK again. Wait for the hold prompt, then hold G20S OK for 2 seconds and release."]
            Text {
                required property string modelData
                text: modelData; width: 730; wrapMode: Text.Wrap
                font.pixelSize: Appearance.px(34); color: "#d8eaff"
            }
        }
    }
    Text {
        x: 100; y: 930; width: 1720; wrapMode: Text.Wrap; font.pixelSize: Appearance.px(31); color: "#a3ddff"
        text: !view.coreOnline ? "Waiting for Visus Core" :
              view.confirm ? "Press F12 again to revoke all devices · Back to cancel" :
              view.approval ? (view.approval.ready ?
                  "Pair a phone? Hold G20S OK for 2 seconds, then release · Back to cancel" :
                  "Release OK and wait for the G20S pairing prompt…") :
              view.retry ? "No pairing approval. OK to retry · Back to cancel" :
              view.qr && view.checking && view.selected === 0 ? (view.notice ||
                  "Scan to check HTTPS · Stop at warnings · OK to start pairing · F12 to pair") :
              view.qr && view.checking ? "Connection check only · Back to close" :
              view.qr ? "Pairing code   ·   Scan now  ·  Expires in " + view.status.remaining + " s" :
              view.notice
    }
    DeviceAccess {
        id: access
        anchors.fill: parent
        visible: view.managing
        devices: view.status.devices ?? []
        focused: view.inControl && !client.running
        onBack: view.managing = false
        onRevoke: identifier => {
            view.managing = false
            view.request("revokeOne", {id: identifier})
        }
    }
}
