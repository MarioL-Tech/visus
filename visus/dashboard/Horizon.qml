import QtQuick

// A single local panorama. Solid mode never loads or animates the scenery.
Item {
    id: view
    property int step: 0
    property bool home: false
    property bool dock: false
    property bool awake: true
    clip: true
    readonly property bool lit: visible && awake && Appearance.wallpaper === "aurora"
    Rectangle { anchors.fill: parent; color: Appearance.night }
    Image {
        visible: view.lit
        // Keep the ridge above the shortcuts. Fade the foreground into
        // the shelf instead of enlarging the wide image to fill the TV.
        width: parent.width + 80; height: 860
        source: view.lit ? "aurora.jpg" : ""
        fillMode: Image.PreserveAspectCrop
        x: -20 - (Appearance.animations ? Math.min(8, view.step) * 5 : 20)
        Behavior on x { enabled: Appearance.animations; NumberAnimation { duration: 840; easing.type: Easing.OutQuart } }
        scale: view.home ? 1 : 1.14
        Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: 580; easing.type: Easing.OutCubic } }
        opacity: view.home ? 1 : .45
        Behavior on opacity { enabled: Appearance.animations; NumberAnimation { duration: 360 } }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "#de060912" }
            GradientStop { position: .63; color: "transparent" }
        }
        visible: view.lit
    }
    Rectangle {
        anchors.fill: parent
        visible: view.lit
        gradient: Gradient {
            GradientStop { position: 0; color: "#79040915" }
            GradientStop { position: .33; color: "transparent" }
            GradientStop { position: .61; color: view.dock ? "#28050914" : "#ac070b16" }
            GradientStop { position: .79; color: "#070910" }
        }
    }
}
