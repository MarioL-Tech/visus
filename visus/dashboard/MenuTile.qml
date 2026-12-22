import QtQuick

// Entries come from the dashboard's built-in menus, never from an overlay.
Item {
    id: tile
    required property var entry
    required property string page
    required property bool chosen
    signal activated()
    readonly property bool category: page === "settings"
    readonly property bool app: ["apps", "edit", "pick"].includes(page)
    readonly property color accent: entry.accent ?? Appearance.accent
    readonly property string secondary: entry.detail ?? ""
    readonly property bool wordmark: ["prime", "disney", "joyn"].includes(entry.action)
    scale: chosen ? 1.025 : 1
    Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: 210; easing.type: Easing.OutCubic } }
    Rectangle {
        anchors.fill: parent; radius: tile.category ? 0 : 24
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Qt.tint("#101625", Qt.alpha(tile.accent, tile.chosen ? .28 : .13)) }
            GradientStop { position: 1; color: "#ec0c1323" }
        }
    }
    Item {
        visible: tile.category; anchors.fill: parent; clip: true
        Image {
            anchors.fill: parent
            source: tile.category ? "light/" + tile.entry.action + ".jpg" : ""
            opacity: tile.chosen ? 1 : .68
            scale: tile.chosen ? 1.12 : 1
            Behavior on opacity { enabled: Appearance.animations; NumberAnimation { duration: 180 } }
            Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: 580; easing.type: Easing.OutCubic } }
        }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: .28; color: "#b00a0f1d" }
                GradientStop { position: .86; color: "transparent" }
            }
        }
    }
    Rectangle {
        anchors.fill: parent; radius: tile.category ? 0 : 24
        color: "transparent"
        border.width: tile.chosen ? 4 : 1
        border.color: tile.chosen ? Appearance.accent : "#26e2edff"
    }
    AppIcon {
        id: mark
        x: tile.wordmark ? (tile.width - width) / 2 : tile.category ? 36 : 78 - width / 2
        y: tile.category ? 27 : (tile.height - height) / 2
        width: tile.wordmark ? 107 : tile.category ? 52 : branded ? 66 : 51
        name: tile.entry.icon ?? tile.entry.action
        tint: tile.category ? (tile.chosen ? Appearance.accent : "#dce6fa") : tile.accent
        scale: tile.chosen ? 1.1 : 1
        Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: 270; easing.type: Easing.OutBack } }
    }
    Column {
        visible: !tile.wordmark
        x: tile.category ? 36 : 146
        y: tile.category ? 104 : (tile.height - height) / 2
        width: tile.width - x - (tile.category ? 124 : 20)
        spacing: 5
        Text {
            width: parent.width; text: tile.entry.title
            color: "white"; font.weight: Font.DemiBold
            font.pixelSize: Appearance.px(tile.app ? 30 : 35)
            fontSizeMode: Text.HorizontalFit; minimumPixelSize: 24; elide: Text.ElideRight
        }
        Text {
            visible: !tile.category && !!tile.secondary
            width: parent.width; text: tile.secondary
            color: "#c5d1e4"; textFormat: Text.PlainText
            font.pixelSize: Appearance.px(25); elide: Text.ElideRight
        }
    }
    Text {
        visible: tile.category && !!tile.secondary
        x: 113; y: 38; text: tile.secondary; color: "white"; font.pixelSize: Appearance.px(25)
    }
    MouseArea { anchors.fill: parent; onClicked: tile.activated() }
}
