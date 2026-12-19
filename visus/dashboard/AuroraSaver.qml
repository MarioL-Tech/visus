import QtQuick

Rectangle {
    id: sky
    required property date now
    required property var player
    signal wake()
    color: "#020712"; clip: true
    readonly property int minute: now.getHours() * 60 + now.getMinutes()
    Image {
        source: "aurora.jpg"; fillMode: Image.PreserveAspectCrop
        width: sky.width * 1.2; height: sky.height * 1.2
        y: -sky.height * .1; opacity: .58
        SequentialAnimation on x {
            running: sky.visible && Appearance.animations; loops: Animation.Infinite
            NumberAnimation { from: 0; to: -sky.width * .2; duration: 105000; easing.type: Easing.InOutSine }
            NumberAnimation { to: 0; duration: 105000; easing.type: Easing.InOutSine }
        }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#98020712" }
            GradientStop { position: .52; color: "#10020712" }
            GradientStop { position: 1; color: "#da020712" }
        }
    }
    Repeater {
        model: 90
        Rectangle {
            required property int index
            x: ((index * 773) % 1920); y: ((index * 247) % 530)
            width: 1 + index % 4; height: width; radius: width
            color: "#d0efff"; opacity: .38
            SequentialAnimation on opacity {
                running: sky.visible && Appearance.animations; loops: Animation.Infinite
                NumberAnimation { to: .08; duration: 1800 + index * 36 }
                NumberAnimation { to: .65; duration: 3100 + index * 23 }
            }
        }
    }
    Column {
        width: 850
        x: 120 + (sky.minute * 197 % 820)
        y: 145 + (sky.minute * 89 % 405)
        Behavior on x { enabled: Appearance.animations; NumberAnimation { duration: 12000; easing.type: Easing.InOutSine } }
        Behavior on y { enabled: Appearance.animations; NumberAnimation { duration: 12000; easing.type: Easing.InOutSine } }
        Text {
            text: Qt.formatDate(sky.now, "dddd, d MMMM")
            color: "#c5e0f6"; font.pixelSize: Appearance.px(36); font.letterSpacing: 2
        }
        Text {
            x: -9; text: Qt.formatTime(sky.now, "HH:mm")
            color: "#f1f8ff"; font.pixelSize: Appearance.px(188); font.weight: Font.Light; font.letterSpacing: -8
        }
        Row {
            visible: !!sky.player?.isPlaying && !!sky.player?.trackTitle
            spacing: 16
            AppIcon { name: "spotify"; width: 40 }
            Text {
                width: 780; height: 40; verticalAlignment: Text.AlignVCenter
                text: [sky.player?.trackTitle, sky.player?.trackArtist].filter(Boolean).join("   ·   ")
                textFormat: Text.PlainText; elide: Text.ElideRight
                font.pixelSize: Appearance.px(30); color: "#e1f3ff"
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
