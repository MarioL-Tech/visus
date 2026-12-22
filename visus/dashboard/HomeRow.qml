import QtQuick

Item {
    id: shelf
    required property var tiles
    required property var shortcuts
    required property var volumeKeys
    required property string volume
    required property bool muted
    required property int row
    required property int selected
    signal chosen(int line, int index, string action)

    component Caption: Text {
        color: "#f1f5fa"; font.pixelSize: Appearance.px(28)
        textFormat: Text.PlainText; elide: Text.ElideRight
    }
    component Target: Rectangle {
        required property bool chosen
        property color resting: "transparent"
        radius: 30
        color: chosen ? Appearance.accent : resting
        scale: chosen ? 1.035 : 1
        Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic } }
        Behavior on color { enabled: Appearance.animations; ColorAnimation { duration: 150 } }
    }
    Row {
        spacing: 16
        Repeater {
            model: shelf.tiles
            Target {
                id: card
                required property var modelData
                required property int index
                width: (shelf.width - 48) / 4; height: 128
                resting: "#bb131d36"
                border.width: chosen ? 0 : 1
                border.color: "#3dcde5ff"
                chosen: shelf.row === 1 && shelf.selected === index
                Row {
                    anchors.centerIn: parent; spacing: 22
                    Glyph {
                        width: 44; name: card.modelData.action
                        tint: card.chosen ? "#0a241e" : "#cdd2db"
                    }
                    Caption {
                        anchors.verticalCenter: parent.verticalCenter
                        text: card.modelData.title; font.pixelSize: Appearance.px(35); font.weight: Font.DemiBold
                        color: card.chosen ? "#09231d" : "white"
                    }
                }
                MouseArea { anchors.fill: parent; onClicked: shelf.chosen(1, card.index, card.modelData.action) }
            }
        }
    }

    Rectangle {
        x: -18; y: 202; width: 1216; height: 218
        radius: 42; color: "#9b0a111f"; border.color: "#37d6eaff"
    }
    Row {
        y: 232; spacing: 16
        Repeater {
            model: shelf.shortcuts
            Rectangle {
                id: app
                required property int index
                required property var modelData
                readonly property bool chosen: shelf.row === 2 && shelf.selected === index
                width: 184; height: 154; radius: 18
                color: Qt.alpha(modelData.accent, chosen ? .27 : .07)
                border.width: chosen ? 3 : 0; border.color: Appearance.accent
                scale: chosen ? 1.07 : 1
                Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic } }
                AppIcon {
                    anchors.horizontalCenter: parent.horizontalCenter; y: app.chosen ? 15 : 39; width: 75
                    Behavior on y { enabled: Appearance.animations; NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
                    name: app.modelData.icon ?? app.modelData.action
                    tint: app.modelData.accent
                }
                Caption {
                    anchors.horizontalCenter: parent.horizontalCenter; y: 106
                    width: 164; horizontalAlignment: Text.AlignHCenter
                    visible: app.chosen
                    text: app.modelData.title; color: "white"
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: 20; font.weight: Font.Medium
                }
                MouseArea { anchors.fill: parent; onClicked: shelf.chosen(2, app.index, app.modelData.action) }
            }
        }
    }
    Rectangle { x: 1228; y: 197; width: 1; height: 199; color: "#38ffffff" }
    Item {
        x: 1286; y: 192; width: 450; height: 260
        Caption { text: "Volume"; font.weight: Font.DemiBold; color: Appearance.muted }
        Caption { anchors.right: parent.right; text: shelf.muted ? "Muted" : shelf.volume }
        Rectangle {
            y: 64; width: parent.width; height: 7; radius: 4; color: "#32343c"
            Rectangle {
                height: parent.height; radius: 4; color: "#83f7d1"
                width: parent.width * (shelf.muted ? 0 : Math.min(1, (parseInt(shelf.volume) || 0) / 100))
                Behavior on width { enabled: Appearance.animations; NumberAnimation { duration: 150 } }
            }
        }
        Row {
            y: 97; spacing: 15
            Repeater {
                model: shelf.volumeKeys
                Target {
                    id: key
                    required property int index
                    required property string modelData
                    width: 140; height: 72
                    chosen: shelf.row === 2 && shelf.selected === shelf.shortcuts.length + index
                    resting: "#191b22"
                    Glyph {
                        anchors.centerIn: parent; width: 33; tint: key.chosen ? "#102033" : "white"
                        name: key.modelData === "mute" && shelf.muted ? "muted" : key.modelData
                    }
                    MouseArea { anchors.fill: parent; onClicked: shelf.chosen(2, shelf.shortcuts.length + key.index, key.modelData) }
                }
            }
        }
        Target {
            id: power
            anchors.right: parent.right; y: 204; width: 176; height: 64
            chosen: shelf.row === 3
            Row {
                anchors.centerIn: parent; spacing: 14
                Glyph { name: "power"; width: 30; tint: power.chosen ? "#142333" : "#bed0e0" }
                Caption { text: "Power"; color: power.chosen ? "#142333" : "#bed0e0" }
            }
            MouseArea { anchors.fill: parent; onClicked: shelf.chosen(3, 0, "power") }
        }
    }
}
