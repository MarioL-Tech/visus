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
    onCanApproveChanged: if (!canApprove) cancel()
    onTargetChanged: cancel()
    onVisibleChanged: {
        cancel()
        if (visible) index = 0
    }

    function cancel() {
        keyboardTarget = ""
        notice = ""
        hold.targetId = ""
        hold.ready = false
        if (hold.running) hold.running = false
    }
    function move(step) {
        cancel()
        index = Math.max(0, Math.min(devices.length - 1, index + step))
    }
    function press(key) {
        if ([Qt.Key_Back, Qt.Key_Backspace, Qt.Key_Escape].includes(key)) {
            if (keyboardTarget || hold.targetId) cancel()
            else back()
        } else if ([Qt.Key_Left, Qt.Key_Up].includes(key)) move(-1)
        else if ([Qt.Key_Right, Qt.Key_Down].includes(key)) move(1)
        else if (canApprove && key === Qt.Key_F12) {
            const accepted = keyboardTarget === target
            cancel()
            if (accepted) revoke(target)
            else keyboardTarget = target
        } else if (canApprove && !hold.pending && !keyboardTarget &&
                   [Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(key)) {
            notice = ""
            hold.targetId = target
            hold.pending = true
            hold.running = true
        }
    }

    Process {
        id: hold
        property string targetId: ""
        property bool ready: false
        property bool pending: false
        command: ["visus-revoke-approval"]
        stdout: SplitParser {
            onRead: line => {
                if (line === "ready" && access.canApprove && hold.targetId === access.target)
                    hold.ready = true
            }
        }
        onExited: (code, status) => {
            const identifier = targetId
            const accepted = ready && code === 0 && status === 0
            pending = false
            targetId = ""
            ready = false
            if (!identifier || !access.canApprove || identifier !== access.target) return
            if (accepted) access.revoke(identifier)
            else access.notice = "No approval. Tap OK to retry, or Back to leave."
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
            text: access.keyboardTarget || hold.targetId ? "Revoke access for this browser only?" :
                  "← / →   Choose browser     ·     OK   Request removal     ·     Back   Leave"
            color: "white"; font.pixelSize: Appearance.px(38)
        }
        Line {
            text: access.keyboardTarget ? "Press F12 again to revoke this pairing. Back cancels." :
                  hold.ready ? "Hold physical G20S OK for 2–6 seconds, then release. Back cancels." :
                  hold.targetId ? "Release OK and wait for the removal prompt…" :
                  access.notice || "A TV keyboard can also confirm with F12 twice."
        }
    }
}
