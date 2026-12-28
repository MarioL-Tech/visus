import QtQuick
import Quickshell.Services.Mpris

// Chrome remains the player. Only the parked browser's MPRIS data is used.
Rectangle {
    id: view
    required property var player
    required property var toggleTarget
    signal action(string command)
    signal dismissed()
    color: "#08090d"
    Current {
        anchors.fill: parent; opacity: .18
        visible: Appearance.wallpaper !== "solid"
    }
    property string choice: "playpause"
    // Chrome still advertises both skips during Spotify's generic ad.
    // Don't guess from duration or hide skips on a song with an artist.
    readonly property bool adLabel: player?.trackTitle === "Advertisement" &&
        !player.trackArtist && !player.trackAlbum
    readonly property var actions: {
        const list = []
        if (!adLabel && player?.canGoPrevious) list.push("previous")
        if (player?.canTogglePlaying) list.push("playpause")
        if (!adLabel && player?.canGoNext) list.push("next")
        list.push("open")
        return list
    }
    function reset() { choice = actions.includes("playpause") ? "playpause" : "open" }
    onVisibleChanged: if (visible) reset()
    onActionsChanged: if (!actions.includes(choice)) reset()
    function move(step) {
        const index = Math.max(0, Math.min(actions.length - 1, actions.indexOf(choice) + step))
        choice = actions[index]
    }
    function activate(command) {
        if (actions.includes(command)) action(command)
    }
    function clock(seconds) {
        const n = Math.floor(seconds)
        return Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0")
    }
    required property real duration
    required property real elapsed

    MouseArea { anchors.fill: parent }
    component Caption: Text {
        textFormat: Text.PlainText
        color: "#c5d9ec"; font.pixelSize: Appearance.px(30)
        elide: Text.ElideRight
    }
    AppIcon { x: 144; y: 94; width: 52; name: "spotify" }
    Caption {
        x: 218; y: 98; text: "Spotify    /    Now Playing"
        font.weight: Font.DemiBold
    }
    Caption {
        anchors.right: parent.right; anchors.rightMargin: 144; y: 98
        text: "‹   Back to Home"
        MouseArea { anchors.fill: parent; anchors.margins: -20; onClicked: view.dismissed() }
    }
    Rectangle {
        x: 144; y: 238; width: 640; height: width
        color: "#14253b"
        Image {
            anchors.fill: parent; source: "aurora.jpg"
            fillMode: Image.PreserveAspectCrop; opacity: .48
        }
        Glyph { anchors.centerIn: parent; width: 148; name: "Music"; tint: "#dfedff" }
        Image {
            anchors.fill: parent
            readonly property string art: view.player?.trackArtUrl ?? ""
            // Chrome publishes a temporary file. Never fetch metadata URLs.
            source: view.visible && /^file:\/\/\/tmp\/\.com\.google\.Chrome\.[a-zA-Z0-9]{6}$/.test(art) ? art : ""
            asynchronous: true; cache: false
            sourceSize.width: 900; sourceSize.height: 900
            fillMode: Image.PreserveAspectCrop
        }
    }
    Item {
        x: 900; y: 238; width: 870; height: 640
        Caption {
            width: parent.width; y: 18; color: "#83f7d1"
            text: view.player?.isPlaying ? "PLAYING" :
                  view.player?.playbackState === MprisPlaybackState.Paused ? "PAUSED" : "SPOTIFY"
            font.letterSpacing: 5; font.pixelSize: Appearance.px(24)
        }
        Caption {
            y: 84; width: parent.width; height: 186; verticalAlignment: Text.AlignVCenter
            text: view.player?.trackTitle || "Spotify"
            wrapMode: Text.Wrap; maximumLineCount: 2; color: "white"
            font.pixelSize: Appearance.px(76); font.weight: Font.DemiBold
        }
        Caption {
            y: 281; width: parent.width; font.pixelSize: Appearance.px(44)
            text: view.player?.trackArtist || ""
        }
        Caption {
            y: 352; width: parent.width; color: "#a9bed6"
            text: view.player?.trackAlbum || ""
        }
        Item {
            visible: view.duration > 0; y: 436; width: parent.width
            Rectangle {
                width: parent.width; height: 6; radius: 3; color: "#465568"
                Rectangle {
                    width: view.duration > 0 ? parent.width * view.elapsed / view.duration : 0
                    height: 6; radius: 3; color: "#83f7d1"
                }
            }
            Caption { y: 17; text: view.clock(view.elapsed); font.pixelSize: Appearance.px(24) }
            Caption { y: 17; anchors.right: parent.right; text: view.clock(view.duration); font.pixelSize: Appearance.px(24) }
        }
        Row {
            y: 530; spacing: 22
            Repeater {
                model: view.actions
                Rectangle {
                    required property string modelData
                    readonly property bool chosen: view.choice === modelData
                    width: modelData === "open" ? 280 : 104; height: 104; radius: 52
                    color: chosen ? "#83f7d1" : "#1f222c"
                    Glyph {
                        visible: parent.modelData !== "open"; anchors.centerIn: parent; width: 42
                        name: parent.modelData === "playpause" ? (view.player?.isPlaying ? "pause" : "play") : parent.modelData
                        tint: parent.chosen ? "#0a192a" : "white"
                    }
                    Caption {
                        visible: parent.modelData === "open"; anchors.centerIn: parent
                        color: parent.chosen ? "#0a192a" : "white"; text: "Open Spotify"
                    }
                    MouseArea {
                        anchors.fill: parent
                        // Only the toggle can change meaning without changing its action name.
                        readonly property var target: parent.modelData === "playpause"
                            ? view.toggleTarget : parent.modelData
                        property var held: null
                        onTargetChanged: held = null
                        onPressed: held = target
                        onCanceled: held = null
                        onClicked: {
                            const original = held
                            held = null
                            if (original && original === target) view.activate(parent.modelData)
                        }
                    }
                }
            }
        }
    }
}
