import QtQuick

// Presentation only. Core verifies the menu identity and the selected index.
Rectangle {
    id: drawer
    required property var buttons
    required property var rows
    required property int selected
    required property string appName
    required property string volume
    signal chosen(int index)
    signal closed()

    readonly property bool confirming: buttons[0] === "cancel"
    readonly property var icons: ({
        smart: "smart", menu: "back",
        scrollUp: "rewind", scrollDown: "forward", nextTab: "apps",
        field: "remote", enter: "forward", address: "browser",
        tab: "forward", backtab: "rewind", home: "home", settings: "settings", playpause: "play", stop: "stop", keyboard: "search",
        rewind: "rewind", forward: "forward", target: "remote", mute: "mute",
        television: "cec", source: "cec", input: "input", on: "power", standby: "power",
        confirm: "power", cancel: "back", saver: "display", pointer: "remote"
    })
    width: 546; height: body.height + 48
    x: parent.width - width - 46; y: (parent.height - height) / 2
    radius: 34
    gradient: Gradient {
        GradientStop { position: 0; color: "#fd233452" }
        GradientStop { position: .42; color: "#fb111927" }
        GradientStop { position: 1; color: "#fb0d1020" }
    }
    border.width: 1; border.color: "#38ffffff"
    transform: Translate { id: slide }
    onVisibleChanged: {
        if (visible && Appearance.animations) reveal.restart()
    }
    NumberAnimation {
        id: reveal; target: slide; property: "x"; from: 145; to: 0
        duration: 265; easing.type: Easing.OutCubic
    }

    component Label: Text {
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: "#edf5ff"
        font.pixelSize: Appearance.px(28)
        verticalAlignment: Text.AlignVCenter
    }
    Column {
        id: body
        width: parent.width - 44; x: 22; y: 24
        Item {
            width: parent.width; height: drawer.confirming || drawer.appName ? 110 : 78
            Label {
                x: 20; y: 2; width: parent.width - 104
                text: drawer.confirming ? "TV standby?" :
                    drawer.buttons[0] === "menu" ? "TV controls" :
                    drawer.buttons[0] === "address" ? "Browser controls" : "Quick settings"
                font.pixelSize: Appearance.px(41); font.weight: Font.DemiBold
            }
            Label {
                x: 20; y: 60; width: parent.width - 40
                font.pixelSize: Appearance.px(24); color: Appearance.accent
                text: drawer.confirming ? "Visus will stay on" : drawer.appName
            }
            Item {
                width: 68; height: 68; anchors.right: parent.right
                Glyph { anchors.centerIn: parent; name: "close"; width: 32; tint: "#b9c9d9" }
                MouseArea { anchors.fill: parent; onClicked: drawer.closed() }
            }
        }
        Repeater {
            model: drawer.buttons
            Item {
                id: line
                required property int index
                required property string modelData
                readonly property bool chosen: drawer.selected === index
                readonly property bool divided: ["playpause", "mute", "source"].includes(modelData)
                readonly property color ink: chosen ? "#102237" : "#eef4fa"
                readonly property bool localMute: modelData === "mute" && drawer.rows[index]?.choices[0] === "Visus mute"
                width: body.width; height: divided ? 78 : 60
                Rectangle {
                    visible: line.divided
                    x: 20; y: 10; width: parent.width - 40; height: 1; color: "#35ffffff"
                }
                Rectangle {
                    width: parent.width; height: 58; y: parent.height - height
                    scale: line.chosen ? 1.015 : 1
                    Behavior on scale {
                        enabled: Appearance.animations
                        NumberAnimation { duration: Appearance.focusDuration; easing.type: Easing.OutCubic }
                    }
                    radius: 24; color: line.chosen ? Appearance.accent : "transparent"
                    Glyph {
                        x: 20; width: 30; anchors.verticalCenter: parent.verticalCenter
                        name: drawer.icons[line.modelData] ?? "settings"; tint: line.ink
                    }
                    Label {
                        x: 72; height: parent.height; width: parent.width - 100 - detail.width
                        text: drawer.rows[line.index]?.choices[0] ?? ""
                        color: line.ink; font.weight: line.chosen ? Font.DemiBold : Font.Normal
                    }
                    Label {
                        id: detail
                        width: Math.min(implicitWidth, 190)
                        height: parent.height; anchors.right: parent.right; anchors.rightMargin: 20
                        font.pixelSize: Appearance.px(23)
                        color: line.chosen ? "#20463e" : "#abc0d2"
                        text: line.localMute ? drawer.volume : !["field", "address"].includes(drawer.buttons[0]) && drawer.appName && ["home", "settings"].includes(line.modelData)
                              ? (drawer.appName === "Spotify" ? "Keep playing" : "Closes app") : ""
                    }
                    MouseArea { anchors.fill: parent; onClicked: drawer.chosen(line.index) }
                }
            }
        }
    }
}
