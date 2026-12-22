import QtQuick

// A presentation surface only. IDs go back to Core, never into a URL or command.
Rectangle {
    id: view
    required property var overlay
    signal selected(string component)
    signal dismissed()
    readonly property var items: overlay?.components ?? []
    readonly property bool hasMore: items.length > 0 && items[items.length - 1].kind === "button"
    readonly property var cards: hasMore ? items.slice(0, -1) : items
    property int index: 0
    property bool more: false
    property bool details: false
    property bool cinematic: false
    // Only the offline picker supplies a shelf. Never resolve a URL from overlay data.
    property int shelf: -1
    function illustration(i) {
        return shelf >= 0 && shelf < 4 ? Qt.resolvedUrl("scenes/film-" + (shelf * 4 + i) + ".jpg") : ""
    }
    readonly property bool motion: cinematic && Appearance.animations
    color: "#fa08090d"
    onOverlayChanged: { index = 0; more = false; details = false }

    function choose(i) {
        if (!cards[i]) return
        index = i
        more = false
        if (!details) {
            details = true
            selected(cards[i].id)
        }
    }
    function keyPress(event) {
        switch (event.key) {
        case Qt.Key_Home: dismissed(); break
        case Qt.Key_Backspace: case Qt.Key_Escape: case Qt.Key_Back:
            if (details) details = false
            else dismissed()
            break
        case Qt.Key_Left: case Qt.Key_Right:
            if (!more && !details)
                index = Math.max(0, Math.min(cards.length - 1, index + (event.key === Qt.Key_Left ? -1 : 1)))
            break
        case Qt.Key_Down: if (!details && hasMore) more = true; break
        case Qt.Key_Up: more = false; break
        case Qt.Key_Select: case Qt.Key_Return: case Qt.Key_Enter:
            if (event.isAutoRepeat) return
            if (details) details = false
            else if (more && hasMore) selected(items[items.length - 1].id)
            else choose(index)
        }
    }

    component Copy: Text {
        color: "#eff6ff"; font.pixelSize: Appearance.px(28)
        textFormat: Text.PlainText; elide: Text.ElideRight
    }
    component Centered: Copy {
        anchors.horizontalCenter: parent.horizontalCenter
        horizontalAlignment: Text.AlignHCenter
    }
    MouseArea { anchors.fill: parent }
    Current {
        anchors.fill: parent; opacity: .18
        visible: !view.cinematic && Appearance.wallpaper !== "solid"
    }
    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter; y: 58
        width: 76; height: width; radius: width / 2
        gradient: Gradient {
            GradientStop { position: 0; color: "#99fff4" }
            GradientStop { position: .6; color: "#4998ee" }
            GradientStop { position: 1; color: "#594fb7" }
        }
        Rectangle {
            anchors.centerIn: parent; radius: width / 2; width: 98; height: width
            border.width: 2; border.color: "#8ccaf3ff"; color: "#1750beff"
            SequentialAnimation on scale {
                running: view.visible && Appearance.animations; loops: Animation.Infinite
                NumberAnimation { to: 1.16; duration: 2100; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1; duration: 2100; easing.type: Easing.InOutSine }
            }
        }
    }
    Centered {
        y: 174; width: 1560; text: view.overlay?.title ?? "For you"
        font.pixelSize: Appearance.px(52); font.weight: Font.DemiBold
    }
    Item {
        x: parent.width - 154; y: 64; width: 84; height: 84
        Glyph { anchors.centerIn: parent; width: 42; name: "close"; tint: "#b1cfe5" }
        MouseArea { anchors.fill: parent; onClicked: view.dismissed() }
    }

    Row {
        anchors.horizontalCenter: parent.horizontalCenter; y: 280; spacing: 40
        Repeater {
            model: view.cards
            Column {
                id: card
                required property int index
                required property var modelData
                readonly property bool chosen: !view.more && view.index === index
                width: 338; spacing: 14
                property real arrival: 1
                Component.onCompleted: if (view.motion) entrance.start()
                SequentialAnimation {
                    id: entrance
                    PropertyAction { target: card; property: "arrival"; value: 0 }
                    PauseAnimation { duration: 85 + card.index * 65 }
                    NumberAnimation { target: card; property: "arrival"; to: 1; duration: 460; easing.type: Easing.OutQuart }
                }
                opacity: Math.max(.001, arrival) * (chosen ? 1 : .78)
                transform: Translate {
                    x: (1 - card.arrival) * (1.5 - card.index) * 124
                    y: (1 - card.arrival) * 155
                }
                Rectangle {
                    width: parent.width; height: 440; radius: 22
                    color: "#132237"
                    scale: card.chosen ? 1.035 : 1
                    Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: 130 } }
                    // Original fallback artwork. No model-supplied image sources.
                    Canvas {
                        visible: artwork.status !== Image.Ready
                        anchors.fill: parent
                        onPaint: {
                            const c = getContext("2d")
                            const i = card.index
                            const g = c.createLinearGradient(0, 0, 0, height)
                            g.addColorStop(0, ["#27265f","#104146","#382356","#522337"][i])
                            g.addColorStop(.72, ["#ff9078","#7dddc1","#d695ff","#ffbd63"][i])
                            g.addColorStop(1, "#122338")
                            c.fillStyle = g
                            c.fillRect(0, 0, width, height)
                        }
                    }
                    // The sun rises behind the silhouette as focus lands.
                    Rectangle {
                        visible: artwork.status !== Image.Ready
                        x: 106 + card.index * 41 - radius
                        y: 199 - radius + (view.cinematic && !card.chosen ? 62 : 0)
                        radius: 72 - card.index * 8
                        width: radius * 2; height: width; color: "#ffebbe"
                        Behavior on y {
                            enabled: view.motion
                            NumberAnimation { duration: 580; easing.type: Easing.OutCubic }
                        }
                    }
                    Canvas {
                        visible: artwork.status !== Image.Ready
                        anchors.fill: parent
                        onPaint: {
                            const c = getContext("2d")
                            const i = card.index
                            for (let layer = 0; layer < 3; ++layer) {
                                c.fillStyle = ["#384064","#232945","#10182a"][layer]
                                c.beginPath()
                                c.moveTo(0, height)
                                for (let x = 0; x <= width + 40; x += 38) {
                                    const y = 225 + layer * 50 + 45 * Math.sin(x / 69 + layer + i * 2)
                                    c.lineTo(x, y)
                                    if (i % 2) c.lineTo(x + 38, y)
                                }
                                c.lineTo(width, height)
                                c.fill()
                            }
                        }
                    }
                    Item {
                        anchors.fill: parent; clip: true
                        visible: artwork.status === Image.Ready
                        Image {
                            id: artwork
                            anchors.fill: parent
                            source: view.illustration(card.index)
                            scale: card.chosen ? 1.075 : 1
                            Behavior on scale {
                                enabled: view.motion
                                NumberAnimation { duration: 620; easing.type: Easing.OutCubic }
                            }
                        }
                    }
                    Copy {
                        visible: artwork.status !== Image.Ready
                        x: 25; y: 33; width: parent.width - 50
                        text: card.modelData.text; font.weight: Font.Bold
                        font.pixelSize: Appearance.px(41); wrapMode: Text.Wrap
                        height: 110
                        fontSizeMode: Text.Fit; minimumPixelSize: 26
                    }
                    Rectangle {
                        anchors.fill: parent; color: "transparent"
                        border.width: card.chosen ? 6 : 1
                        border.color: card.chosen ? "#83f7d1" : "#38ffffff"
                    }
                    MouseArea { anchors.fill: parent; onClicked: view.choose(card.index) }
                }
                Copy {
                    width: parent.width; text: card.modelData.text
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: 23
                    font.weight: Font.DemiBold; font.pixelSize: Appearance.px(31)
                }
                Copy {
                    width: parent.width; text: card.modelData.detail ?? "Availability unknown"
                    color: "#bdd3ed"; font.pixelSize: Appearance.px(24)
                }
            }
        }
    }
    Rectangle {
        visible: view.hasMore; y: 852; height: 64
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(780, moreLabel.implicitWidth + 82); radius: 32
        color: view.more ? "#83f7d1" : "#22384e"
        Centered {
            id: moreLabel
            anchors.verticalCenter: parent.verticalCenter; width: parent.width - 52
            color: view.more ? "#0e2031" : "#ddf2ff"
            text: view.hasMore ? view.items[view.items.length - 1].text : ""
        }
        MouseArea { anchors.fill: parent; onClicked: view.selected(view.items[view.items.length - 1].id) }
    }
    Centered {
        y: 958; width: 1660; color: "#bdd3ed"
        text: view.overlay?.text ?? "OK for details    ·    Back to dismiss"
    }
    Rectangle {
        property real reveal: view.details ? 1 : 0
        Behavior on reveal {
            enabled: view.motion
            NumberAnimation { duration: 280; easing.type: Easing.OutCubic }
        }
        visible: reveal > 0; enabled: view.details; opacity: reveal
        anchors.fill: parent; color: "#ce030814"
        MouseArea { anchors.fill: parent; onClicked: view.details = false }
        Rectangle {
            anchors.centerIn: parent
            width: view.cinematic ? 1390 : 1420
            height: view.cinematic ? 542 : Math.max(542, description.implicitHeight + 184)
            radius: 34
            scale: .32 + .68 * parent.reveal
            anchors.horizontalCenterOffset: (1 - parent.reveal) * (view.index - 1.5) * 378
            color: "#112139"; border.color: "#689cd4f0"
            Image {
                x: 32; y: 37; width: 360; height: 468
                visible: view.cinematic; source: view.illustration(view.index)
            }
            Column {
                id: description
                x: view.cinematic ? 448 : 64; y: 56; width: parent.width - x - 64; spacing: 20
                Copy {
                    width: parent.width; text: view.cards[view.index]?.text ?? ""
                    height: Math.min(implicitHeight, 245)
                    fontSizeMode: view.cinematic ? Text.FixedSize : Text.Fit
                    minimumPixelSize: 28
                    wrapMode: view.cinematic ? Text.NoWrap : Text.Wrap
                    font.pixelSize: Appearance.px(view.cinematic ? 46 : 40); font.weight: Font.DemiBold
                }
                Copy {
                    width: parent.width; text: view.cards[view.index]?.detail ?? "Availability unknown"
                    height: Math.min(implicitHeight, 145)
                    fontSizeMode: view.cinematic ? Text.FixedSize : Text.Fit
                    minimumPixelSize: 22
                    wrapMode: view.cinematic ? Text.NoWrap : Text.Wrap
                    color: "#9dddf7"
                }
                Copy {
                    width: parent.width; wrapMode: Text.Wrap
                    height: Math.min(implicitHeight, 350)
                    maximumLineCount: view.cinematic ? 5 : 10
                    fontSizeMode: view.cinematic ? Text.FixedSize : Text.Fit
                    minimumPixelSize: 26
                    font.pixelSize: Appearance.px(34)
                    text: view.cards[view.index]?.reason ?? "No further details available."
                }
            }
            Copy { visible: !view.cinematic; x: 64; y: parent.height - 99; text: "OK or Back to return"; color: "#a7c7df" }
        }
    }
}
