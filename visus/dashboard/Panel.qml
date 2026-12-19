import QtQuick

Rectangle {
    id: panel
    property bool highlighted: false
    property color surface: "#ee1c1e26"
    property color base: "#f012131a"
    radius: 20
    border.width: highlighted ? 3 : 1
    border.color: highlighted ? Appearance.accent : "#20ffffff"
    gradient: Gradient {
        GradientStop { position: 0; color: panel.highlighted ? "#183e39" : panel.surface }
        GradientStop { position: 1; color: panel.highlighted ? "#102621" : panel.base }
    }
    scale: highlighted ? 1.018 : 1
    Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic } }
}
