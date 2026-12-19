import QtQuick
import Quickshell.Io

FocusScope {
    id: view
    signal closed(bool goHome)
    readonly property bool promptActive: confirming
    focus: true
    property bool available: false
    property string power: "unknown"
    property string notice: ""
    property bool confirming: false
    property int selected: 0
    readonly property var actions: [
        ["status", "Refresh status", "radio"], ["source", "Use Visus HDMI", "Videos"],
        ["input", "TV input selector", "auto"], ["on", "Wake TV", "power"],
        ["quieter", "TV volume down", "down"], ["louder", "TV volume up", "up"],
        ["mute", "Toggle TV mute", "muted"], ["standby", "TV standby", "power"]
    ]

    function select(index) {
        if (request.running || (!available && index !== 0)) return
        selected = index
        const action = actions[index][0]
        if (action === "standby" && !confirming) {
            confirming = true
            return
        }
        confirming = false
        notice = ""
        request.command = ["visusctl", "cec." + action, "{}"]
        request.running = true
    }
    Component.onCompleted: {
        forceActiveFocus()
        select(0)
    }
    Process {
        id: request
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const result = JSON.parse(text)
                    if (typeof result.available !== "boolean") throw new Error("Unavailable")
                    view.available = result.available === true
                    view.power = result.power || "unknown"
                    view.notice = result.busy ? "Controller busy. Try again." :
                        !view.available ? "Connect a compatible adapter, then refresh status." :
                        result.requested === "status" ? "" : "Request sent to libCEC. Refresh to check TV power."
                } catch (error) {
                    view.available = false
                    view.notice = "Cannot reach Visus Core. Try refreshing status."
                }
                if (!view.available) view.selected = 0
            }
        }
    }
    Keys.onPressed: event => {
        event.accepted = true
        if (event.key === Qt.Key_Home) closed(true)
        else if ([Qt.Key_Back, Qt.Key_Backspace, Qt.Key_Escape].includes(event.key)) {
            if (confirming) confirming = false
            else closed(false)
        } else if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(event.key)) {
            if (!event.isAutoRepeat) select(selected)
        } else if (available && !confirming && !request.running) {
            if (event.key === Qt.Key_Left && selected % 2) selected--
            if (event.key === Qt.Key_Right && selected % 2 === 0) selected++
            if (event.key === Qt.Key_Up && selected >= 2) selected -= 2
            if (event.key === Qt.Key_Down && selected < actions.length - 2) selected += 2
        }
    }

    Rectangle { anchors.fill: parent; color: Appearance.night }
    MouseArea { anchors.fill: parent }
    component Caption: Text {
        color: "#edf5ff"
        font.pixelSize: Appearance.px(32)
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }
    Glyph { x: 98; y: 80; width: 75; name: "Videos"; tint: Appearance.accent }
    Caption { x: 206; y: 74; text: "HDMI-CEC"; font.pixelSize: Appearance.px(58); font.weight: Font.DemiBold }
    Caption {
        x: 100; y: 190; color: Appearance.muted
        text: request.running ? "Contacting HDMI-CEC controller…" : !view.available ? "No accessible CEC adapter" :
              "CEC adapter ready   ·   TV power: " + view.power + "   ·   Commands depend on TV support."
    }
    Grid {
        x: 100; y: 275; columns: 2; spacing: 30
        Repeater {
            model: view.actions
            delegate: Panel {
                required property int index
                required property var modelData
                width: 845; height: 124
                highlighted: view.selected === index
                opacity: view.available || index === 0 ? 1 : 0.35
                Glyph { x: 38; anchors.verticalCenter: parent.verticalCenter; width: 51; name: modelData[2] }
                Caption {
                    x: 122; anchors.verticalCenter: parent.verticalCenter; font.bold: true
                    text: view.confirming && index === view.selected ? "Standby? Press again to confirm" : modelData[1]
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        if (view.confirming && index !== view.selected) view.confirming = false
                        view.select(index)
                    }
                }
            }
        }
    }
    Caption {
        x: 95; y: 937; width: 1720; color: Appearance.accent
        text: view.confirming ? "This turns off the TV, not Visus.   Enter   Confirm      Back   Cancel" :
              view.notice || "↑ ↓ ← →   Navigate      Enter   Select      Back   Settings      Home   Dashboard"
    }
}
