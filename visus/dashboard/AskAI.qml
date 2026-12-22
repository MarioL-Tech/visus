import QtQuick

// Local recommendations only. No account, viewer history or model request.
FocusScope {
    id: view
    signal closed(bool goHome)
    property int mood: 0
    property bool browsing: false
    readonly property var shelves: [
        {title:"Make me laugh", icon:"happy", films:[
            ["Hot Fuzz", 2007, "A relentlessly serious police officer moves to a suspiciously perfect village. Watch for the small jokes that turn into big plot points."],
            ["Ratatouille", 2007, "A tiny chef with a very good nose turns a Paris kitchen upside down. A warm comedy about finding your place."],
            ["Game Night", 2018, "Friends mistake a real kidnapping for a party game. Pick this for a fast comedy with a mystery underneath."],
            ["School of Rock", 2003, "A substitute teacher turns his class into a band. The kids get the best lines and the best solos."]]},
        {title:"Unwind", icon:"waves", films:[
            ["Chef", 2014, "A chef starts over with a food truck and a road trip with his son. A relaxed evening of music, cooking and second chances."],
            ["Kiki’s Delivery Service", 1989, "A young witch starts a delivery business in a seaside town. Quiet flights over rooftops make this a gentle escape."],
            ["The Intern", 2015, "A retired executive joins a busy startup. The unlikely friendship at its center keeps the story light."],
            ["Perfect Days", 2023, "A Tokyo cleaner finds pleasure in music, trees and small routines. A slow, observant film for a quiet night."]]},
        {title:"Keep me guessing", icon:"search", films:[
            ["Knives Out", 2019, "A detective questions the family of a wealthy crime writer. Each new detail changes who looks suspicious."],
            ["Arrival", 2016, "A linguist tries to communicate with mysterious visitors. The puzzle rewards attention to language and time."],
            ["The Prestige", 2006, "Two rival magicians turn their acts into an obsession. Watch closely as each trick is explained."],
            ["Rear Window", 1954, "A photographer confined to his apartment suspects a neighbor of murder. You have to weigh the clues from his window."]]},
        {title:"Take me away", icon:"film", films:[
            ["The Martian", 2015, "An astronaut stranded on Mars has to grow food and rebuild contact with Earth. An adventure driven by practical problem solving."],
            ["Spirited Away", 2001, "A girl enters a bathhouse for spirits to save her parents. Every room opens onto another strange world."],
            ["Jurassic Park", 1993, "A tour of a dinosaur park goes wrong. The sense of wonder makes the sudden danger feel even bigger."],
            ["Interstellar", 2014, "A pilot travels beyond the solar system to find a new home for humanity. Huge landscapes meet a very personal race against time."]]}
    ]
    function choose(index) {
        mood = index
        browsing = true
    }
    Keys.onPressed: event => {
        event.accepted = true
        if (event.key === Qt.Key_Home) closed(true)
        else if (browsing) picks.keyPress(event)
        else if ([Qt.Key_Back, Qt.Key_Backspace, Qt.Key_Escape].includes(event.key)) closed(false)
        else if (event.key === Qt.Key_Left) mood = Math.max(0, mood - 1)
        else if (event.key === Qt.Key_Right) mood = Math.min(shelves.length - 1, mood + 1)
        else if (!event.isAutoRepeat && [Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(event.key)) choose(mood)
    }

    readonly property bool motion: visible && Appearance.animations
    readonly property int spotlight: browsing ? picks.index : mood
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#111734" }
            GradientStop { position: .65; color: "#080f21" }
            GradientStop { position: 1; color: "#070910" }
        }
    }
    // The ribbons and halo are rasterized once. Animate texture positions,
    // not the canvas paint loop, on the little TV computer.
    Current {
        width: 2180; height: 900; x: -180; y: 58
        step: view.spotlight; drift: view.motion && !picks.details
        opacity: .46
    }
    Current {
        width: 2180; height: 850; x: -60; y: -86; rotation: 180
        step: 3 - view.spotlight; drift: view.motion && !picks.details
        opacity: .25
    }
    Canvas {
        width: 780; height: 780
        x: -20 + view.spotlight * 390; y: 155
        Behavior on x {
            enabled: view.motion
            NumberAnimation { duration: 440; easing.type: Easing.OutCubic }
        }
        onPaint: {
            const c = getContext("2d")
            const light = c.createRadialGradient(390, 390, 0, 390, 390, 390)
            light.addColorStop(0, "#855eff")
            light.addColorStop(.46, "#356d95")
            light.addColorStop(1, "transparent")
            c.fillStyle = light
            c.fillRect(0, 0, width, height)
        }
    }
    Repeater {
        model: 36
        Rectangle {
            required property int index
            x: (index * 743) % 1920
            y: 35 + (index * 431) % 984
            width: index % 4 + 2; height: width; radius: width
            color: index % 2 ? "#96fff4" : "#c6afff"
            opacity: .36
            SequentialAnimation on opacity {
                running: view.motion && !picks.details
                loops: Animation.Infinite
                NumberAnimation { to: .8; duration: 1000 + index * 64; easing.type: Easing.InOutSine }
                NumberAnimation { to: .12; duration: 1200 + index * 47; easing.type: Easing.InOutSine }
            }
        }
    }
    MouseArea { anchors.fill: parent }
    component Caption: Text {
        anchors.horizontalCenter: parent.horizontalCenter
        color: "white"; textFormat: Text.PlainText
        font.pixelSize: Appearance.px(29)
    }
    Item {
        anchors.fill: parent
        enabled: !view.browsing
        opacity: view.browsing ? 0 : 1
        scale: view.browsing ? 1.12 : 1
        Behavior on opacity { enabled: view.motion; NumberAnimation { duration: 160 } }
        Behavior on scale { enabled: view.motion; NumberAnimation { duration: 340; easing.type: Easing.OutCubic } }
        Item {
            anchors.horizontalCenter: parent.horizontalCenter; y: 60; width: 140; height: width
            Rectangle {
                anchors.fill: parent; radius: width / 2
                color: "#25565bae"; border.color: "#608b9bff"; border.width: 2
                RotationAnimation on rotation {
                    running: view.motion && !view.browsing; loops: Animation.Infinite
                    from: 0; to: 360; duration: 5400
                }
                Rectangle { x: 63; y: -7; width: 14; height: 14; radius: 7; color: "#8affed" }
                Rectangle { x: 65; y: 135; width: 10; height: 10; radius: 5; color: "#dec1ff" }
            }
            Glyph {
                anchors.centerIn: parent; width: 84; name: "spark"; tint: "#bdb5ff"
                rotation: view.mood * 90
                Behavior on rotation { enabled: view.motion; NumberAnimation { duration: 540; easing.type: Easing.OutBack } }
            }
        }
        Caption { y: 223; text: "What are you in the mood for?"; font.pixelSize: Appearance.px(58); font.weight: Font.DemiBold }
        Caption { y: 320; text: "AI not connected  ·  Browse handpicked films offline"; color: "#c5bfff" }
        Row {
            x: 195; y: 435; spacing: 40
            Repeater {
                model: view.shelves
                Panel {
                    id: tile
                    required property int index
                    required property var modelData
                    width: 350; height: 228
                    highlighted: view.mood === index
                    property real arrival: 1
                    Component.onCompleted: if (view.motion) entrance.start()
                    SequentialAnimation {
                        id: entrance
                        PropertyAction { target: tile; property: "arrival"; value: 0 }
                        PauseAnimation { duration: tile.index * 65 }
                        NumberAnimation { target: tile; property: "arrival"; to: 1; duration: 420; easing.type: Easing.OutCubic }
                    }
                    opacity: Math.max(.001, arrival)
                    transform: Translate { y: (1 - tile.arrival) * 112 }
                    Glyph {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 42; width: 76; name: modelData.icon
                        tint: tile.highlighted ? Appearance.accent : "#b7acff"
                        scale: tile.highlighted ? 1.17 : .88
                        Behavior on scale { enabled: view.motion; NumberAnimation { duration: 350; easing.type: Easing.OutBack } }
                    }
                    Caption { y: 149; text: modelData.title; font.weight: Font.DemiBold }
                    MouseArea { anchors.fill: parent; onClicked: view.choose(index) }
                }
            }
        }
        Caption { y: 760; text: "No viewing history used. Streaming availability hasn’t been checked."; color: Appearance.muted }
        Caption { y: 924; text: "← →  Choose a mood      OK  Show films      Back  Apps" }
        MouseArea {
            x: 1760; y: 60; width: 96; height: 96
            onClicked: view.closed(false)
            Glyph { anchors.centerIn: parent; width: 42; name: "close" }
        }
    }

    Picks {
        id: picks
        color: "#55050a16"
        cinematic: true
        anchors.fill: parent
        enabled: view.browsing
        visible: opacity > 0
        opacity: view.browsing ? 1 : 0
        Behavior on opacity { enabled: view.motion; NumberAnimation { duration: 175 } }
        overlay: view.browsing ? ({
            title: view.shelves[view.mood].title,
            text: "Offline picks  ·  OK for details  ·  Back to moods",
            components: view.shelves[view.mood].films.map((film, i) => ({
                id: "film" + i, text: film[0], detail: film[1] + " · Availability unknown", reason: film[2]
            }))
        }) : null
        onDismissed: view.browsing = false
    }
}
