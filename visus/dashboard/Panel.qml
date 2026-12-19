import QtQuick

Rectangle {
    id: panel
    property bool highlighted: false
    property color surface: "#db162334"
    property color base: "#e4101926"
    radius: 16
    border.width: highlighted ? 3 : 1
    border.color: highlighted ? Appearance.ice : "#20ffffff"
    gradient: Gradient {
        GradientStop { position: 0; color: panel.highlighted ? "#254763" : panel.surface }
        GradientStop { position: 1; color: panel.highlighted ? "#182e46" : panel.base }
    }
    scale: highlighted ? 1.018 : 1
    Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic } }
}
