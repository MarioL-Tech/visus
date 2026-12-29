import QtQuick
import Quickshell

// Only the Apps grid uses this preference. An OK or click (including a
// paired remote's navigation) chooses a destination, never a new default.
Rectangle {
    id: view
    required property bool eligible
    signal official()
    signal home()

    readonly property string preference: Quickshell.env("VISUS_APPS_YOUTUBE") || "flowtube"
    // No native adapter until there is an isolated TV build. Never look up
    // an arbitrary desktop client on PATH or substitute a web page.
    readonly property var flowClient: null
    readonly property string tileDetail: preference === "official" ? "Official" :
        preference === "ask" ? "Ask every time" :
        preference === "flowtube" ? "FlowTube" : "Check setting"
    readonly property string tileHint: preference === "flowtube" && !flowClient
        ? "FlowTube unavailable  ·  OK for options" : ""
    readonly property var choices: flowClient && preference === "ask"
        ? ["Back", "FlowTube", "Official YouTube"] : ["Back", "Official YouTube"]
    property int cursor: 0

    visible: false
    color: "#090e1b"
    onEligibleChanged: if (!eligible) visible = false

    function open() {
        if (!eligible || visible) return
        if (preference === "official") official()
        else if (preference === "flowtube" && flowClient) flowClient.open()
        else {
            cursor = 0
            visible = true
        }
    }
    function choose(index) {
        if (!eligible || !visible) return
        visible = false
        if (index === 0) return
        if (index === choices.length - 1) official()
        else if (index === 1 && flowClient) flowClient.open()
    }
    function keyPress(event) {
        event.accepted = true
        if (event.isAutoRepeat) return
        switch (event.key) {
        case Qt.Key_Home: visible = false; home(); break
        case Qt.Key_Escape: case Qt.Key_Backspace: case Qt.Key_Back: visible = false; break
        case Qt.Key_Up: case Qt.Key_Left: cursor = Math.max(0, cursor - 1); break
        case Qt.Key_Down: case Qt.Key_Right: cursor = Math.min(choices.length - 1, cursor + 1); break
        case Qt.Key_Return: case Qt.Key_Select: case Qt.Key_Enter: choose(cursor); break
        }
    }

    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
    Column {
        x: 360; y: 198; width: 1200; spacing: 22
        Text {
            text: "APPS    /    YOUTUBE"
            color: Appearance.accent; font.pixelSize: Appearance.px(26); font.letterSpacing: 4
        }
        Text {
            text: view.preference !== "ask" && view.preference !== "flowtube" ? "Check YouTube setting" :
                  !view.flowClient ? "FlowTube unavailable" : "Open with"
            color: "white"; font.pixelSize: Appearance.px(64); font.weight: Font.DemiBold
        }
        Text {
            text: "Choose for this launch only"
            color: Appearance.muted; font.pixelSize: Appearance.px(32)
        }
        Item { width: 1; height: 6 }
        Repeater {
            model: view.choices
            Panel {
                id: option
                required property int index
                required property string modelData
                width: 1200; height: 120
                highlighted: view.cursor === index
                Glyph {
                    x: 44; anchors.verticalCenter: parent.verticalCenter; width: 42
                    name: option.index === 0 ? "back" : "play"
                    tint: option.highlighted ? Appearance.accent : Appearance.muted
                }
                Text {
                    x: 124; anchors.verticalCenter: parent.verticalCenter
                    text: option.modelData; color: "white"
                    font.pixelSize: Appearance.px(38); font.weight: Font.DemiBold
                }
                MouseArea {
                    anchors.fill: parent
                    property bool armed: false
                    onPressed: armed = true
                    onVisibleChanged: armed = false
                    onCanceled: armed = false
                    onClicked: {
                        if (!armed) return
                        armed = false
                        view.choose(option.index)
                    }
                }
            }
        }
    }
}
