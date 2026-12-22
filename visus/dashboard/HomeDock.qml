import QtQuick

Item {
    id: dock
    required property date now
    required property var entries
    required property int current
    required property bool connected
    required property bool muted
    signal choose(int index)
    signal mediaRequested()

    Column {
        x: 112; y: 265
        Text {
            x: -9
            color: "#f7fbff"; font.pixelSize: Appearance.px(150)
            font.weight: Font.Light; font.letterSpacing: -8
            text: Qt.formatTime(dock.now, "HH:mm")
        }
        Row {
            spacing: 22
            Text {
                color: "#83f7d1"; font.pixelSize: Appearance.px(30)
                text: Qt.formatDate(dock.now, "dddd, d MMMM")
            }
            Glyph { visible: !dock.connected; name: "network"; width: 36; tint: "#ffd39a" }
            Glyph { visible: dock.muted; name: "muted"; width: 36; tint: "#d7efff" }
        }
    }

    Rectangle {
        x: 88; y: 759; width: 1744; height: 214; radius: 61
        color: "#9b0a111f"; border.color: "#37d6eaff"
        Rectangle {
            x: 49 + Math.max(0, dock.current) * 182 + (dock.current >= 6 ? 32 : 0)
            y: 191; width: 158; height: 4; radius: 2; color: Appearance.accent
            visible: dock.current >= 0
            Behavior on x { enabled: Appearance.animations; NumberAnimation { duration: 290; easing.type: Easing.OutCubic } }
        }
    }
    Item {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 974; width: 220; height: 93
        visible: dock.current >= 0
        Row {
            anchors.centerIn: parent; spacing: 15
            Text { text: "⌄"; color: Appearance.accent; font.pixelSize: Appearance.px(26) }
            Text { text: "Media"; color: "#dfedff"; font.pixelSize: Appearance.px(26) }
        }
        MouseArea { anchors.fill: parent; onClicked: dock.mediaRequested() }
    }

    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 802; spacing: 22; rightPadding: 32
        Repeater {
            model: dock.entries
            Item {
                id: tile
                required property int index
                required property var modelData
                readonly property bool chosen: dock.current === index
                readonly property color ink: modelData.accent ?? "#8dc6ff"
                width: 160; height: 166
                transform: Translate { x: tile.index >= 6 ? 32 : 0 }
                Rectangle {
                    visible: tile.index === 6
                    x: -27; y: 25; width: 1; height: 88; color: "#75cce6ff"
                }
                Rectangle {
                    width: parent.width; height: 138; radius: tile.index < 6 ? 38 : 69
                    y: tile.chosen ? -14 : 0
                    Behavior on y {
                        enabled: Appearance.animations
                        NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic }
                    }
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.tint("#141a2b", Qt.alpha(tile.ink, tile.chosen ? .51 : .23)) }
                        GradientStop { position: 1; color: "#bf0b1020" }
                    }
                    border.width: tile.chosen ? 4 : 1
                    border.color: tile.chosen ? Appearance.accent : "#40d4e6ff"
                    AppIcon {
                        anchors.centerIn: parent
                        width: tile.index < 6 ? 74 : 56
                        name: tile.modelData.icon ?? tile.modelData.action
                        tint: tile.modelData.accent ?? "#e5f4ff"
                        scale: tile.chosen ? 1.16 : .93
                        Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: 300; easing.type: Easing.OutBack } }
                    }
                }
                Text {
                    width: parent.width + 60; x: -30; y: -76
                    horizontalAlignment: Text.AlignHCenter; color: "#eff8ff"
                    opacity: tile.chosen ? 1 : 0
                    Behavior on opacity { enabled: Appearance.animations; NumberAnimation { duration: 140 } }
                    text: tile.modelData.title; font.pixelSize: Appearance.px(25)
                    font.weight: Font.DemiBold; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 20
                }
                MouseArea { anchors.fill: parent; anchors.topMargin: -16; onClicked: dock.choose(tile.index) }
            }
        }
    }
}
