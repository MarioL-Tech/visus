import QtQuick

// A presentation surface only. IDs go back to Core, never into a URL or command.
Rectangle {
    id: view
    required property var overlay
    // Offline Ask AI has no Core deadline.
    property var acceptsInput: () => true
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
    readonly property bool motion: Appearance.animations
    color: cinematic ? "#fa08090d" : "#08090d"
    onOverlayChanged: { index = 0; more = false; details = false }

    function choose(i) {
        if (!acceptsInput() || !cards[i]) return
        index = i
        more = false
        if (!details) {
            details = true
            selected(cards[i].id)
        }
    }
    function keyPress(event) {
        if (!acceptsInput()) return
        switch (event.key) {
        case Qt.Key_Home: dismissed(); break
        case Qt.Key_Backspace: case Qt.Key_Escape: case Qt.Key_Back:
            if (event.isAutoRepeat) return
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

    component PickTarget: MouseArea {
        anchors.fill: parent
        property var pressedRow: null
        signal activated()
        onPressed: pressedRow = view.acceptsInput() ? view.overlay : null
        onCanceled: pressedRow = null
        onClicked: {
            const row = pressedRow
            pressedRow = null
            if (row && row === view.overlay && view.acceptsInput()) activated()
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
    // Four original abstract prints, chosen by position, never by title or genre.
    // Paint once per print; only the scene graph moves on focus.
    component Print: Canvas {
        required property int design
        onDesignChanged: requestPaint()
        onPaint: {
            const c = getContext("2d")
            const i = Math.max(0, Math.min(3, design))
            c.save()
            c.scale(width / 338, height / 440)
            function wash(top, middle, base) {
                const g = c.createLinearGradient(0, 0, 0, 440)
                g.addColorStop(0, top)
                g.addColorStop(.52, middle)
                g.addColorStop(1, base)
                c.fillStyle = g
                c.fillRect(0, 0, 338, 440)
            }
            function disc(x, y, r, color) {
                c.beginPath()
                c.arc(x, y, r, 0, 2 * Math.PI)
                c.fillStyle = color
                c.fill()
            }
            function beam(x, y, endX, endY, color, weight) {
                c.beginPath()
                c.moveTo(x, y)
                c.lineTo(endX, endY)
                c.strokeStyle = color
                c.lineWidth = weight
                c.stroke()
            }
            if (i === 0) {
                // Eclipse and orbital trails.
                wash("#240f31", "#ea533a", "#200f32")
                for (let j = 1; j <= 88; ++j)
                    disc((j * 179) % 338, (j * j * 23) % 270, j % 5 ? .8 : 1.6, "#ffe3bd")
                for (let r = 151; r > 94; r -= 4)
                    disc(182, 152, r, "rgba(255,154,58,0.12)")
                disc(182, 152, 96, "#fff2ae")
                disc(174, 146, 92, "#28132f")
                for (let j = 0; j < 17; ++j)
                    beam(-12, 277 + j * 3, 350, 78 + j * 3, j % 4 ? "#fa8253" : "#ffda84", j % 4 ? 1 : 2)
                disc(103, 226, 11, "#fff3ca")
            } else if (i === 1) {
                // Luminous doorway and its reflection.
                wash("#081732", "#277291", "#121235")
                for (let j = 0; j < 9; ++j) {
                    const d = j * 17
                    c.strokeStyle = j === 7 ? "#efffff" : "#54d9fb"
                    c.lineWidth = j === 7 ? 6 : 1.5
                    c.strokeRect(d - 10, d * 1.6 - 109, 358 - 2 * d, 334 - d * 1.6)
                }
                c.fillStyle = "#b3fbff"
                c.fillRect(126, 109, 86, 116)
                for (let j = 0; j < 70; ++j) {
                    const offset = (j * 43) % 29
                    beam(128 - j + offset, 228 + j * 2, 196 + j + offset, 228 + j * 2,
                         j % 3 ? "#91f5ff" : "#5096be", 1.3)
                }
                for (let j = -6; j <= 6; ++j)
                    beam(169 + j * 21, 225, 169 + j * 147, 440, "#57c4f1", 1)
            } else if (i === 2) {
                // Folded silk, drawn as two crossing fans of fine threads.
                wash("#170e36", "#4e267f", "#170e30")
                for (let j = 0; j < 130; ++j) {
                    c.beginPath()
                    c.moveTo(-2, 30 + j * 1.8)
                    c.bezierCurveTo(155, 445 - j * 3, 206, -92 + j, 341, 145 + j * 1.4)
                    c.strokeStyle = j % 6 ? "#ba74fd" : "#ffe2ff"
                    c.lineWidth = .9
                    c.stroke()
                }
                for (let j = 0; j < 60; ++j) {
                    c.beginPath()
                    c.moveTo(-2, 148 + j * 2)
                    c.bezierCurveTo(120, 25 + j * 4, 220, 447 - j, 341, 52 + j * 2)
                    c.strokeStyle = j % 4 ? "#f573af" : "#ffcfcb"
                    c.stroke()
                }
            } else {
                // Overlapping architectural fins cut through a gold disc.
                wash("#092133", "#228a82", "#152637")
                disc(178, 138, 98, "#ffd287")
                for (let j = 0; j < 12; ++j) {
                    const x = j * 32 - 24
                    const y = 55 + (j * 53) % 128
                    c.fillStyle = j % 2 ? "#103245" : "#15556a"
                    c.beginPath()
                    c.moveTo(x, y)
                    c.lineTo(x + 76, y + 86)
                    c.lineTo(x + 76, 440)
                    c.lineTo(x, 440)
                    c.fill()
                    beam(x, y, x + 76, y + 86, "#ffecab", 2)
                    beam(x + 1, y + 2, x + 1, 420, "#62daca", 2)
                }
            }
            c.restore()
        }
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
        PickTarget { onActivated: view.dismissed() }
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
                width: 338; spacing: view.cinematic ? 14 : 32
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
                    x: (1 - card.arrival) * ((view.cards.length - 1) / 2 - card.index) * 124
                    y: (1 - card.arrival) * 155
                }
                Rectangle {
                    width: parent.width; height: 440; radius: 22
                    color: "#132237"
                    scale: card.chosen ? 1.035 : 1
                    Behavior on scale { enabled: Appearance.animations; NumberAnimation { duration: 130 } }
                    Item {
                        anchors.fill: parent; clip: true
                        visible: artwork.status !== Image.Ready
                        Print {
                            anchors.fill: parent
                            design: card.index
                            scale: card.chosen ? 1.08 : 1
                            Behavior on scale {
                                enabled: Appearance.animations
                                NumberAnimation { duration: 550; easing.type: Easing.OutCubic }
                            }
                        }
                        Rectangle {
                            anchors.fill: parent
                            gradient: Gradient {
                                GradientStop { position: Math.max(0, (caption.y - 100) / 440); color: "transparent" }
                                GradientStop { position: caption.y / 440; color: "#e5080d1a" }
                                GradientStop { position: 1; color: "#080d1a" }
                            }
                        }
                        Copy {
                            id: caption
                            x: 22; y: 404 - height; width: parent.width - 44
                            height: Math.min(implicitHeight, 278)
                            text: card.modelData.text; font.weight: Font.Bold
                            font.pixelSize: Appearance.px(42); wrapMode: Text.Wrap
                            fontSizeMode: Text.Fit; minimumPixelSize: 16
                            verticalAlignment: Text.AlignBottom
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
                    Rectangle {
                        anchors.fill: parent; color: "transparent"
                        border.width: card.chosen ? 6 : 1
                        border.color: card.chosen ? "#83f7d1" : "#38ffffff"
                    }
                    PickTarget { onActivated: view.choose(card.index) }
                }
                Copy {
                    visible: view.cinematic
                    width: parent.width; text: card.modelData.text
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: 23
                    font.weight: Font.DemiBold; font.pixelSize: Appearance.px(31)
                }
                Copy {
                    horizontalAlignment: view.cinematic ? Text.AlignLeft : Text.AlignHCenter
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
        PickTarget { onActivated: view.selected(view.items[view.items.length - 1].id) }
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
        // Back immediately returns control to the row. A following arrow
        // must not show a different explanation in the outgoing panel.
        visible: reveal > 0 && (view.cinematic || view.details)
        enabled: view.details; opacity: reveal
        anchors.fill: parent; color: "#ce030814"
        PickTarget { onActivated: view.details = false }
        Rectangle {
            anchors.centerIn: parent
            width: view.cinematic ? 1390 : 1660
            height: view.cinematic ? 542 : Math.max(708, description.implicitHeight + 184)
            radius: 34
            scale: .32 + .68 * parent.reveal
            anchors.horizontalCenterOffset: (1 - parent.reveal) * (view.index - (view.cards.length - 1) / 2) * 378
            color: "#112139"; border.color: "#689cd4f0"
            Print {
                visible: !view.cinematic
                design: view.index
                x: 52; anchors.verticalCenter: parent.verticalCenter
                width: 442; height: 576
            }
            Image {
                x: 32; y: 37; width: 360; height: 468
                visible: view.cinematic; source: view.illustration(view.index)
            }
            Column {
                id: description
                x: view.cinematic ? 448 : 554
                y: view.cinematic ? 56 : Math.max(56, (parent.height - height - 90) / 2)
                width: parent.width - x - 64; spacing: 20
                Copy {
                    width: parent.width; text: view.cards[view.index]?.text ?? ""
                    height: Math.min(implicitHeight, 245)
                    fontSizeMode: view.cinematic ? Text.FixedSize : Text.Fit
                    minimumPixelSize: 28
                    wrapMode: view.cinematic ? Text.NoWrap : Text.Wrap
                    font.pixelSize: Appearance.px(view.cinematic ? 46 : 54); font.weight: Font.DemiBold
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
            Copy { visible: !view.cinematic; x: description.x; y: parent.height - 99; text: "OK or Back to return"; color: "#a7c7df" }
        }
    }
}
