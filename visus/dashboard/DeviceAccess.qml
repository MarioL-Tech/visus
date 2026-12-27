import QtQuick
import Quickshell.Io

Rectangle {
    id: access
    required property var devices
    required property bool focused
    signal back()
    signal revoke(string identifier)
    color: Appearance.night
    property int index: 0
    readonly property var device: devices[index]
    readonly property string target: device?.id ?? ""
    readonly property bool canApprove: visible && focused && Window.active && !!target
    property string keyboardTarget: ""
    property string notice: ""
    property Process hold: null
    onCanApproveChanged: if (!canApprove) cancel()
    onTargetChanged: cancel()
    onVisibleChanged: {
        cancel()
        if (visible) index = 0
    }

    function cancel() {
        const client = hold
        hold = null
        keyboardTarget = ""
        notice = ""
        if (client) {
            client.startup.stop()
            client.running = false
            client.destroy()
        }
    }
    function move(step) {
        cancel()
        index = Math.max(0, Math.min(devices.length - 1, index + step))
    }
    function press(key) {
        if ([Qt.Key_Back, Qt.Key_Backspace, Qt.Key_Escape].includes(key)) {
            if (keyboardTarget || hold) cancel()
            else back()
        } else if ([Qt.Key_Left, Qt.Key_Up].includes(key)) move(-1)
        else if ([Qt.Key_Right, Qt.Key_Down].includes(key)) move(1)
        else if (canApprove && key === Qt.Key_F12) {
            const accepted = keyboardTarget === target
            cancel()
            if (accepted) revoke(target)
            else keyboardTarget = target
        } else if (canApprove && !hold && !keyboardTarget &&
                   [Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(key)) {
            const client = removalCheck.createObject(access, { targetId: target })
            if (!client) { notice = "Check unavailable. Tap OK to retry, or Back to leave."; return }
            notice = ""
            hold = client
            client.startup.start()
            client.running = true
        }
    }

    Component {
        id: removalCheck
        Process {
            id: check
            required property string targetId
            property bool launched: false
            property bool ready: false
            command: ["visus-revoke-approval"]

            function current() {
                return access.hold === check && access.canApprove &&
                    !access.keyboardTarget && access.target === targetId
            }
            function finish(accepted) {
                if (!current()) return
                access.cancel()
                if (accepted) access.revoke(targetId)
                else access.notice = "No approval. Tap OK to retry, or Back to leave."
            }

            // A missing executable may never emit exited. Stop this timer
            // at started, not at the receiver's later readiness message.
            property Timer startup: Timer {
                interval: 5000
                onTriggered: if (!check.launched) check.finish(false)
            }
            onStarted: {
                if (!current()) return
                launched = true
                startup.stop()
            }
            stdout: SplitParser {
                onRead: line => {
                    if (line === "ready" && check.current()) check.ready = true
                }
            }
            onExited: (code, status) => finish(ready && code === 0 && status === 0)
        }
    }

    MouseArea { anchors.fill: parent }
    Column {
        x: 140; y: 120; width: 1640; spacing: 38
        component Line: Text {
            width: 1640
            color: Appearance.muted
            font.pixelSize: Appearance.px(34)
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
        }
        Line {
            text: "Paired devices"
            color: "white"; font.pixelSize: Appearance.px(64); font.bold: true
        }
        Line {
            text: "Match this ID with the one below Check connection in the paired browser. Each browser has its own ID."
        }
        Line {
            text: "‹   " + (access.index + 1) + " of " + access.devices.length +
                  "   ›     ·     Paired " + (access.device?.paired ?? "")
        }
        Line {
            text: access.target
            color: Appearance.accent; font.pixelSize: Appearance.px(74); font.bold: true
        }
        Line {
            text: access.keyboardTarget || access.hold ? "Revoke access for this browser only?" :
                  "← / →   Choose browser     ·     OK   Request removal     ·     Back   Leave"
            color: "white"; font.pixelSize: Appearance.px(38)
        }
        Line {
            text: access.keyboardTarget ? "Press F12 again to revoke this pairing. Back cancels." :
                  access.hold?.ready ? "Hold physical G20S OK for 2–6 seconds, then release. Back cancels." :
                  access.hold ? "Release OK and wait for the removal prompt…" :
                  access.notice || "A TV keyboard can also confirm with F12 twice."
        }
    }
}
