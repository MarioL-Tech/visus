import QtQuick

Rectangle {
    id: sky
    required property date now
    required property var player
    signal wake()
    color: "#050608"; clip: true
    readonly property int minute: now.getHours() * 60 + now.getMinutes()
    Current {
        anchors.fill: parent; drift: true; opacity: .30
        visible: Appearance.wallpaper !== "solid"
        step: Appearance.animations ? sky.minute : 0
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
            AppIcon { name: "spotify"; width: 48; anchors.verticalCenter: parent.verticalCenter }
            Column {
                spacing: 4
                Text {
                    width: 780; text: sky.player?.trackTitle ?? ""
                    textFormat: Text.PlainText; elide: Text.ElideRight
                    font.pixelSize: Appearance.px(34); font.weight: Font.DemiBold; color: "#edf5ff"
                }
                Text {
                    width: 780; text: sky.player?.trackArtist ?? ""; visible: !!text
                    textFormat: Text.PlainText; elide: Text.ElideRight
                    font.pixelSize: Appearance.px(28); color: Appearance.accent
                }
            }
        }
    }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: sky.wake()
        onWheel: sky.wake()
    }
}
