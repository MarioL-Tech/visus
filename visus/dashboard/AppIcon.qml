import QtQuick
import Quickshell

// The Nix launcher supplies a read-only directory. Standalone previews
// without it still have the original local fallback marks.
Item {
    id: icon
    required property string name
    property color tint: "#98ddff"
    height: width
    readonly property string directory: Quickshell.env("VISUS_LOGOS") || ""
    readonly property bool branded: ["jellyfin", "youtube", "netflix", "prime", "disney", "spotify", "joyn"].includes(name)
    readonly property bool fallback: logo.status !== Image.Ready
    Image {
        id: logo
        anchors.centerIn: parent
        width: icon.width * ({ prime: 1.65, disney: 1.5, joyn: 1.35, youtube: 1.23 }[icon.name] ?? 1)
        height: icon.height
        fillMode: Image.PreserveAspectFit
        mipmap: true
        source: icon.directory && icon.branded ? "file://" + icon.directory + "/" + icon.name + ".png" : ""
    }
    Glyph {
        visible: !icon.branded || (icon.fallback && icon.name === "jellyfin")
        width: parent.width
        name: icon.name
        tint: icon.tint
    }
    Rectangle {
        anchors.centerIn: parent
        visible: icon.fallback && icon.name === "youtube"
        width: parent.width * 1.24; height: width * .7; radius: width * .19
        color: "#ff1435"
        Glyph { anchors.centerIn: parent; name: "play"; width: parent.height * .71 }
    }
    Text {
        anchors.centerIn: parent
        visible: icon.fallback && icon.name === "joyn"
        text: "joyn"; font.weight: Font.Black; font.pixelSize: icon.width * .61
        font.letterSpacing: -2; color: "white"
    }
    Text {
        anchors.centerIn: parent
        visible: icon.fallback && icon.name === "netflix"
        text: "N"; font.weight: Font.Black; font.pixelSize: icon.width * 1.14; color: "#ff1734"
    }
    Rectangle {
        visible: icon.fallback && icon.name === "spotify"
        width: parent.width; height: width; radius: width / 2; color: "#1ed760"
        Glyph { name: "waves"; width: parent.width; tint: "#081610" }
    }
    Item {
        anchors.centerIn: parent
        width: icon.width * 1.6; height: icon.height
        visible: icon.fallback && (icon.name === "prime" || icon.name === "disney")
        Text {
            anchors.centerIn: parent
            text: icon.name === "prime" ? "prime" : "Disney+"
            font.pixelSize: icon.width * (icon.name === "prime" ? .43 : .33)
            font.italic: icon.name === "disney"; font.bold: true; color: "white"
        }
        Glyph { anchors.centerIn: parent; width: icon.width; name: icon.name === "prime" ? "smile" : "arc"; tint: "#43cfff" }
    }
}
