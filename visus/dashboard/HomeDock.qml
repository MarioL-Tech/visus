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
        x: 112; y: 534
        visible: dock.current >= 0
        width: hint.width + 54; height: 58; radius: 29
        color: "#df101820"
        Row {
            id: hint
            anchors.centerIn: parent
            spacing: 16
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "↓"; font.pixelSize: 34; color: Appearance.accent
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "Local files & phone sharing"
                font.pixelSize: Appearance.px(26); color: "#eff8ff"
            }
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
                width: 160; height: 194
                transform: Translate { x: tile.index >= 6 ? 32 : 0 }
                Rectangle {
                    visible: tile.index === 6
                    x: -27; y: 25; width: 1; height: 88; color: "#75cce6ff"
                }
                Rectangle {
                    width: parent.width; height: 138; radius: 32
                    y: tile.chosen ? -14 : 0
                    Behavior on y {
                        enabled: Appearance.animations
                        NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic }
                    }
                    gradient: Gradient {
                        GradientStop { position: 0; color: tile.chosen ? "#193c34" : "#1b1d25" }
                        GradientStop { position: 1; color: tile.chosen ? "#102924" : "#101116" }
                    }
                    border.width: tile.chosen ? 4 : 1
                    border.color: tile.chosen ? Appearance.accent : "#40d4e6ff"
                    AppIcon {
                        anchors.centerIn: parent
                        width: tile.index < 6 ? 74 : 56
                        name: tile.modelData.icon ?? tile.modelData.action
                        tint: tile.modelData.accent ?? "#e5f4ff"
                    }
                }
                Text {
                    width: parent.width + 20; x: -10; y: 148
                    horizontalAlignment: Text.AlignHCenter; color: "#eff8ff"
                    opacity: tile.chosen ? 1 : .65
                    text: tile.modelData.title; font.pixelSize: Appearance.px(25)
                    font.weight: Font.DemiBold; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 20
                }
                MouseArea { anchors.fill: parent; onClicked: dock.choose(tile.index) }
            }
        }
    }
}
