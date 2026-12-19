import QtQuick

Rectangle {
    id: widget
    required property var player
    required property int selected
    signal choose(int index)
    width: 604; height: 118; radius: 22
    color: "#f112141a"; border.color: "#35ffffff"

    component Button: Rectangle {
        required property int index
        readonly property bool chosen: widget.selected === index
        radius: 16
        color: chosen ? Appearance.accent : "transparent"
        height: 96; y: 11
        MouseArea { anchors.fill: parent; onClicked: widget.choose(parent.index) }
    }
    Button {
        id: open
        index: 0; x: 11; width: 390
        AppIcon { x: 18; width: 56; name: "spotify"; anchors.verticalCenter: parent.verticalCenter }
        Column {
            x: 94; width: 282; anchors.verticalCenter: parent.verticalCenter; spacing: 5
            Text {
                width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                color: open.chosen ? "#0d2135" : "white"; font.weight: Font.DemiBold
                font.pixelSize: Appearance.px(29); text: widget.player?.trackTitle || "Spotify"
            }
            Text {
                width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                color: open.chosen ? "#20463e" : "#b3cce4"; font.pixelSize: Appearance.px(23)
                text: widget.player ? (widget.player.trackArtist || "Now Playing") : "Return to player"
            }
        }
    }
    Repeater {
        model: 2
        Button {
            required property int modelData
            index: modelData + 1
            x: 407 + modelData * 94; width: 92
            enabled: modelData === 1 || !!widget.player?.canTogglePlaying
            opacity: enabled ? 1 : .35
            Glyph {
                anchors.centerIn: parent; width: 34
                tint: parent.chosen ? "#102237" : "#eef6ff"
                name: parent.modelData === 1 ? "close" : widget.player?.isPlaying ? "pause" : "play"
            }
        }
    }
}
