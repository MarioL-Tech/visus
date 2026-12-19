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
        radius: 16
        color: chosen ? "#e4f4ff" : resting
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
                resting: "#ad0c1726"
                chosen: shelf.row === 1 && shelf.selected === index
                Glyph {
                    x: 36; anchors.verticalCenter: parent.verticalCenter
                    width: 54; name: card.modelData.action
                    tint: card.chosen ? "#143958" : "#dcecff"
                }
                Column {
                    x: 120; anchors.verticalCenter: parent.verticalCenter; spacing: 5
                    Caption {
                        text: card.modelData.title; font.pixelSize: Appearance.px(36); font.weight: Font.DemiBold
                        color: card.chosen ? "#0d2135" : "white"
                    }
                    Caption {
                        width: 280; text: card.modelData.detail; font.pixelSize: Appearance.px(24)
                        color: card.chosen ? "#39566c" : "#bfcede"
                    }
                }
                MouseArea { anchors.fill: parent; onClicked: shelf.chosen(1, card.index, card.modelData.action) }
            }
        }
    }

    Caption { x: 8; y: 192; text: "Quick launch"; font.weight: Font.DemiBold; color: "#cad6e4" }
    Row {
        y: 248; spacing: 16
        Repeater {
            model: shelf.shortcuts
            Rectangle {
                id: app
                required property int index
                required property var modelData
                readonly property bool chosen: shelf.row === 2 && shelf.selected === index
                width: 184; height: 154; radius: 18
                color: chosen ? "#20354c" : "transparent"
                border.width: chosen ? 3 : 0; border.color: Appearance.ice
                scale: chosen ? 1.07 : 1
                Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic } }
                AppIcon {
                    anchors.horizontalCenter: parent.horizontalCenter; y: 15; width: 75
                    name: app.modelData.icon ?? app.modelData.action
                    tint: app.modelData.accent
                }
                Caption {
                    anchors.horizontalCenter: parent.horizontalCenter; y: 106
                    width: 164; horizontalAlignment: Text.AlignHCenter
                    text: app.modelData.title; color: app.chosen ? "white" : "#ced9e7"
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: 20; font.weight: Font.Medium
                }
                MouseArea { anchors.fill: parent; onClicked: shelf.chosen(2, app.index, app.modelData.action) }
            }
        }
    }
    Rectangle { x: 1228; y: 197; width: 1; height: 199; color: "#38ffffff" }
    Item {
        x: 1286; y: 192; width: 450; height: 260
        Caption { text: "Volume"; font.weight: Font.DemiBold; color: "#cad6e4" }
        Caption { anchors.right: parent.right; text: shelf.muted ? "Muted" : shelf.volume }
        Rectangle {
            y: 64; width: parent.width; height: 7; radius: 4; color: "#344457"
            Rectangle {
                height: parent.height; radius: 4; color: "#b3def6"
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
                    resting: "#151f2d"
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
