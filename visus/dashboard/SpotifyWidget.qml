import QtQuick
import Quickshell.Services.Mpris

Rectangle {
    id: widget
    required property var player
    required property var closeTarget
    required property var toggleTarget
    required property real progress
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
        MouseArea {
            anchors.fill: parent
            // Open and Close share the parked PID and matching player (or
            // absence). Losing that player changes Open into an app request.
            readonly property var target: parent.index === 1 ? widget.toggleTarget : widget.closeTarget
            property var held: null
            onTargetChanged: held = null
            onPressed: held = target
            onCanceled: held = null
            onClicked: {
                const original = held
                held = null
                if (original && original === target) widget.choose(parent.index)
            }
        }
    }
    Button {
        id: open
        index: 0; x: 11; width: 390
        AppIcon { x: 18; width: 56; name: "spotify"; anchors.verticalCenter: parent.verticalCenter }
        Column {
            x: 94; width: 282; anchors.verticalCenter: parent.verticalCenter; spacing: 3
            anchors.verticalCenterOffset: widget.progress >= 0 ? -6 : 0
            Text {
                width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                color: open.chosen ? "#0d2135" : "white"; font.weight: Font.DemiBold
                font.pixelSize: Appearance.px(29); text: widget.player?.trackTitle || "Spotify"
            }
            Text {
                width: parent.width; elide: Text.ElideRight; textFormat: Text.PlainText
                color: open.chosen ? "#20463e" : "#b3cce4"; font.pixelSize: Appearance.px(23)
                text: widget.player?.playbackState === MprisPlaybackState.Paused
                      ? "Paused" + (widget.player.trackArtist ? "  ·  " + widget.player.trackArtist : "")
                      : widget.player?.trackArtist || (widget.player?.isPlaying ? "Now playing" : "Return to player")
            }
        }
        Rectangle {
            visible: widget.progress >= 0
            x: 94; y: 81; width: 282; height: 4; radius: 2
            color: open.chosen ? "#509d89" : "#40505e"
            Rectangle {
                width: parent.width * Math.max(0, Math.min(1, widget.progress))
                height: parent.height; radius: 2
                color: open.chosen ? "#0d2135" : Appearance.accent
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
