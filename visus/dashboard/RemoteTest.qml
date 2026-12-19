import QtQuick

// Only controls delivered to this focused view. Never inspect key text or devices.
FocusScope {
    id: test
    signal finished()
    property int seen: 0
    property int last: -1
    property int presses: 0
    property int repeats: 0
    property int clicks: 0
    property bool moved: false
    readonly property var labels: ["Up", "Left", "OK", "Right", "Down"]
    readonly property var arrows: [Qt.Key_Up, Qt.Key_Left, Qt.Key_Return, Qt.Key_Right, Qt.Key_Down]

    Keys.onPressed: event => {
        event.accepted = true
        if (event.key === Qt.Key_Home) { finished(); return }
        if ([Qt.Key_Back, Qt.Key_Escape, Qt.Key_Backspace].includes(event.key)) {
            if (!event.isAutoRepeat) finished()
            return
        }
        const index = [Qt.Key_Select, Qt.Key_Enter].includes(event.key) ? 2 : arrows.indexOf(event.key)
        if (index < 0) return
        last = index
        seen |= 1 << index
        if (event.isAutoRepeat) repeats++
        else presses++
        flash.restart()
    }
    Timer { id: flash; interval: 260 }
    Rectangle { anchors.fill: parent; color: "#060f1d" }
    component Label: Text {
        color: "#eaf6ff"; font.pixelSize: Appearance.px(33)
        textFormat: Text.PlainText
    }
    Label { x: 104; y: 82; text: "Remote test"; font.pixelSize: Appearance.px(64); font.bold: true }
    Label { x: 108; y: 186; text: "Press each direction and OK. Hold an arrow, then move and click the air mouse."; color: Appearance.muted }
    Repeater {
        model: test.labels
        Panel {
            required property int index
            required property string modelData
            x: 128 + [1, 0, 1, 2, 1][index] * 228
            y: 307 + [0, 1, 1, 1, 2][index] * 158
            width: 208; height: 138
            highlighted: test.last === index && flash.running
            Label {
                anchors.centerIn: parent
                text: parent.modelData
                font.bold: true
                color: (test.seen & (1 << parent.index)) ? "#86edca" : Appearance.muted
            }
        }
    }
    Column {
        x: 970; y: 330; spacing: 28
        Label {
            text: test.seen === 31 ? "All five controls received" : "Green means received"
            color: test.seen === 31 ? "#86edca" : "#9edbff"
            font.pixelSize: Appearance.px(44); font.bold: true
        }
        Label { text: "Last key    ·    " + (test.labels[test.last] ?? "—") }
        Label { text: "Presses    " + test.presses + "      Auto-repeats    " + test.repeats }
        Label { text: "Pointer    ·    " + (test.moved ? "Movement received" : "Waiting for movement") }
        Label { text: "Primary clicks    " + test.clicks }
    }
    Label { x: 108; y: 833; text: "All input sources count. Home, Menu, media and volume keep their normal actions."; color: Appearance.muted }
    Label { x: 108; y: 931; text: "Back   ·   Return to System and clear results"; color: "#9edbff" }
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        onPositionChanged: mouse => {
            if (previousX >= 0 && (mouse.x !== previousX || mouse.y !== previousY)) test.moved = true
            previousX = mouse.x
            previousY = mouse.y
        }
        property real previousX: -1
        property real previousY: -1
        onClicked: test.clicks++
    }
}
