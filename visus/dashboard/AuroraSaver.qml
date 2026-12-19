import QtQuick

Rectangle {
    id: sky
    required property date now
    required property var player
    signal wake()
    color: "#050608"; clip: true
    readonly property int minute: now.getHours() * 60 + now.getMinutes()
    Current {
        anchors.fill: parent; drift: true; opacity: .48
        visible: Appearance.wallpaper !== "solid"
        step: sky.minute
    }
    Column {
        width: 850
        x: 120 + (sky.minute * 197 % 820)
        y: 145 + (sky.minute * 89 % 405)
        Behavior on x { enabled: Appearance.animations; NumberAnimation { duration: 12000; easing.type: Easing.InOutSine } }
        Behavior on y { enabled: Appearance.animations; NumberAnimation { duration: 12000; easing.type: Easing.InOutSine } }
        Text {
            text: Qt.formatDate(sky.now, "dddd, d MMMM")
            color: "#83f7d1"; font.pixelSize: Appearance.px(36); font.letterSpacing: 2
        }
        Text {
            x: -9; text: Qt.formatTime(sky.now, "HH:mm")
            color: "#f1f8ff"; font.pixelSize: Appearance.px(148); font.weight: Font.Light; font.letterSpacing: -8
        }
        Row {
            visible: !!sky.player?.isPlaying && !!sky.player?.trackTitle
            spacing: 16
            AppIcon { name: "spotify"; width: 40 }
            Text {
                width: 780; height: 40; verticalAlignment: Text.AlignVCenter
                text: [sky.player?.trackTitle, sky.player?.trackArtist].filter(Boolean).join("   ·   ")
                textFormat: Text.PlainText; elide: Text.ElideRight
                font.pixelSize: Appearance.px(30); color: Appearance.accent
            }
        }
    }
    MouseArea {
        anchors.fill: parent; hoverEnabled: true
        onPositionChanged: sky.wake()
        onPressed: sky.wake()
        onWheel: sky.wake()
    }
}
