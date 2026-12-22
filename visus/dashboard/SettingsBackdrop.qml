import QtQuick

// Continue the selected category's artwork behind its controls.
Rectangle {
    id: backdrop
    required property string category
    anchors.fill: parent
    color: Appearance.night
    clip: true
    Image {
        visible: Appearance.wallpaper !== "solid"
        anchors.right: parent.right; anchors.top: parent.top
        width: 2070; height: 690
        source: visible ? "light/" + backdrop.category + ".jpg" : ""
        opacity: .64
        transformOrigin: Item.TopRight
        NumberAnimation on scale {
            running: Appearance.animations && backdrop.visible
            from: 1.18; to: 1; duration: 720; easing.type: Easing.OutQuart
        }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#0008090d" }
            GradientStop { position: .63; color: Appearance.night }
        }
    }
}
