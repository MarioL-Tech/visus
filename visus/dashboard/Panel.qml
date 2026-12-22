import QtQuick

Rectangle {
    id: panel
    property bool highlighted: false
    property color surface: "#da20293b"
    property color base: "#d011192b"
    radius: 20
    border.width: highlighted ? 3 : 1
    border.color: highlighted ? Appearance.accent : "#20ffffff"
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: panel.highlighted ? "#155550" : panel.surface }
        GradientStop { position: 1; color: panel.highlighted ? "#182b44" : panel.base }
    }
    scale: highlighted ? 1.018 : 1
    Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic } }
}
