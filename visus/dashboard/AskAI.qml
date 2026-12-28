import QtQuick

// OK on a mood always opens offline films. A broker can offer one extra action.
FocusScope {
    id: view
    signal closed(bool goHome)
    signal ask(int mood)
    signal withdraw()
    property string offer: ""
    property bool waiting: false
    property bool sending: false
    property bool unconfirmed: false
    property bool asking: false
    readonly property bool inControl: visible && activeFocus && Window.active
    Timer { id: returnHint; interval: 4000 }
    function sessionEnded() {
        if (inControl && waiting && !browsing) returnHint.restart()
    }
    onInControlChanged: if (!inControl) {
        returnHint.stop()
        if (waiting) withdraw()
    }
    onMoodChanged: returnHint.stop()
    onBrowsingChanged: returnHint.stop()
    onOfferChanged: {
        asking = false
        if (offer) returnHint.stop()
    }
    onWaitingChanged: asking = waiting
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
        if (waiting) return
        asking = false
        mood = index
        browsing = true
    }
    Keys.onPressed: event => {
        event.accepted = true
        const back = [Qt.Key_Back, Qt.Key_Backspace, Qt.Key_Escape].includes(event.key)
        const ok = [Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(event.key)
        if (event.key === Qt.Key_Home) closed(true)
        else if (browsing) picks.keyPress(event)
        else if (waiting) {
            if (back && !event.isAutoRepeat) withdraw()
        } else if (asking) {
            if (back || event.key === Qt.Key_Up) asking = false
            else if (ok && !event.isAutoRepeat) ask(mood)
        } else if (back) closed(false)
        else if (event.key === Qt.Key_Down && offer) asking = true
        else if (event.key === Qt.Key_Left) mood = Math.max(0, mood - 1)
        else if (event.key === Qt.Key_Right) mood = Math.min(shelves.length - 1, mood + 1)
        else if (!event.isAutoRepeat && ok) choose(mood)
    }

    readonly property bool motion: visible && Appearance.animations
    readonly property var scenes: ["daybreak", "stillwater", "afterdark", "orbit"]
    readonly property var themes: ["Comedy", "Feel-good", "Mystery", "Adventure"]
    readonly property var leads: [
        "Fast jokes, unlikely heroes and a little chaos.",
        "Gentle stories for a slower evening.",
        "Follow the clues. Question the obvious.",
        "New worlds, impossible odds and a long way home."
    ]
    function artwork(i) { return Qt.resolvedUrl("scenes/" + scenes[i] + ".jpg") }
    Rectangle { anchors.fill: parent; color: "#060815" }
    // Fade the upper layers over the previous scene. Leave the base opaque
    // so rapid direction changes never expose a black frame.
    Repeater {
        model: 4
        Image {
            required property int index
            anchors.centerIn: parent
            width: parent.width; height: parent.height
            source: view.artwork(index)
            fillMode: Image.PreserveAspectCrop
            visible: opacity > 0
            opacity: view.mood >= index ? 1 : 0
            Behavior on opacity { enabled: view.motion; NumberAnimation { duration: 480; easing.type: Easing.InOutSine } }
            scale: view.browsing ? 1.16 : 1.035
            Behavior on scale { enabled: view.motion; NumberAnimation { duration: 820; easing.type: Easing.OutQuart } }
            transform: Translate {
                SequentialAnimation on x {
                    running: view.motion && !picks.details && view.mood === index
                    loops: Animation.Infinite
                    NumberAnimation { to: -28; duration: 8000; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 28; duration: 12000; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0; duration: 8000; easing.type: Easing.InOutSine }
                }
            }
        }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: "#e0060815" }
            GradientStop { position: .39; color: "#88060815" }
            GradientStop { position: .69; color: "transparent" }
        }
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#44060815" }
            GradientStop { position: .35; color: "transparent" }
            GradientStop { position: .65; color: "#bf060815" }
            GradientStop { position: .89; color: "#060815" }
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
        scale: view.browsing ? 1.07 : 1
        Behavior on opacity { enabled: view.motion; NumberAnimation { duration: 180 } }
        Behavior on scale { enabled: view.motion; NumberAnimation { duration: 340; easing.type: Easing.OutCubic } }
        Item {
            x: 108; y: 68; width: 70; height: width
            Rectangle {
                anchors.fill: parent; radius: width / 2
                color: "#322f3761"; border.color: "#8cdbedff"; border.width: 2
                RotationAnimation on rotation {
                    running: view.motion && !view.browsing; loops: Animation.Infinite
                    from: 0; to: 360; duration: 5400
                }
                Rectangle { x: 30; y: -5; width: 10; height: 10; radius: 5; color: "#8affed" }
                Rectangle { x: 31; y: 66; width: 8; height: 8; radius: 4; color: "#dec1ff" }
            }
            Glyph {
                anchors.centerIn: parent; width: 42; name: "spark"; tint: "#edeeff"
                rotation: view.mood * 90
                Behavior on rotation { enabled: view.motion; NumberAnimation { duration: 540; easing.type: Easing.OutBack } }
            }
        }
        Text {
            x: 203; y: 81; text: "Ask AI"; color: "white"
            font.pixelSize: Appearance.px(36); font.weight: Font.Bold
        }
        Rectangle {
            x: 358; y: 81; width: 218; height: 46; radius: 23
            color: "#3310182b"; border.color: "#65dedfff"
            Caption {
                anchors.verticalCenter: parent.verticalCenter
                text: view.asking ? "Actuarius" : "Offline picks"
                font.pixelSize: Appearance.px(24)
            }
        }
        Repeater {
            model: 4
            Item {
                id: hero
                required property int index
                readonly property bool chosen: view.mood === index
                x: 112; y: 261; width: 1160; height: 300
                // Slide the new headline in without drawing two titles over one another.
                visible: chosen
                opacity: chosen ? 1 : 0
                Behavior on opacity { enabled: view.motion; NumberAnimation { duration: 220 } }
                transform: Translate {
                    x: hero.chosen ? 0 : hero.index < view.mood ? -95 : 95
                    Behavior on x { enabled: view.motion; NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
                }
                Text {
                    color: "#b1ffed"; text: "0" + (hero.index + 1) + "    /    " + view.themes[hero.index].toUpperCase()
                    font.pixelSize: Appearance.px(25); font.letterSpacing: 4; font.weight: Font.Bold
                }
                Text {
                    x: -6; y: 48; width: parent.width; text: view.shelves[hero.index].title
                    color: "white"; font.pixelSize: Appearance.px(108); font.weight: Font.Bold
                    font.letterSpacing: -3; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 70
                }
                Text {
                    y: 199; text: view.leads[hero.index]; color: "#f0effb"
                    font.pixelSize: Appearance.px(34)
                }
            }
        }
        Row {
            x: 1636; y: 618; spacing: 10
            Repeater {
                model: 4
                Rectangle {
                    required property int index
                    width: view.mood === index ? 68 : 20; height: 7; radius: 4
                    color: view.mood === index ? Appearance.accent : "#69ffffff"
                    Behavior on width { enabled: view.motion; NumberAnimation { duration: 270; easing.type: Easing.OutCubic } }
                }
            }
        }
        Row {
            x: 112; y: 676; spacing: 32
            Repeater {
                model: view.shelves
                Item {
                    id: tile
                    required property int index
                    required property var modelData
                    readonly property bool highlighted: view.mood === index
                    width: 400; height: 225
                    clip: true
                    scale: highlighted && !view.asking ? 1.045 : 1
                    Behavior on scale { enabled: view.motion; NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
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
                    Image {
                        anchors.fill: parent; source: view.artwork(tile.index)
                        scale: tile.highlighted ? 1.14 : 1
                        Behavior on scale { enabled: view.motion; NumberAnimation { duration: 750; easing.type: Easing.OutQuart } }
                    }
                    Rectangle {
                        anchors.fill: parent
                        gradient: Gradient {
                            GradientStop { position: 0; color: "#11060711" }
                            GradientStop { position: .34; color: "transparent" }
                            GradientStop { position: .95; color: "#ef060815" }
                        }
                    }
                    Rectangle {
                        x: 22; y: 20; width: 54; height: 54; radius: 27; color: "#aa060815"
                        Glyph { anchors.centerIn: parent; width: 32; name: tile.modelData.icon; tint: "white" }
                    }
                    Text {
                        x: 26; y: 156; width: 354; text: tile.modelData.title; color: "white"
                        font.pixelSize: Appearance.px(31); font.weight: Font.DemiBold
                    }
                    Rectangle {
                        anchors.fill: parent; color: tile.highlighted ? "transparent" : "#36050919"
                        border.color: tile.highlighted ? (view.asking ? "#96ffffff" : Appearance.accent) : "#30ffffff"
                        border.width: tile.highlighted ? 5 : 1
                    }
                    MouseArea { anchors.fill: parent; onClicked: view.choose(tile.index) }
                }
            }
        }
        Rectangle {
            visible: !!view.offer
            x: 112; y: 944; width: Math.max(350, label.implicitWidth + 120); height: 76; radius: 38
            color: view.asking ? Appearance.accent : "#c11c2942"
            Glyph {
                x: 28; anchors.verticalCenter: parent.verticalCenter; width: 34
                name: "spark"; tint: view.asking ? "#101525" : Appearance.accent
            }
            Text {
                id: label
                x: 82; anchors.verticalCenter: parent.verticalCenter
                color: view.asking ? "#101525" : "white"
                font.pixelSize: Appearance.px(27); font.weight: Font.DemiBold
                text: view.unconfirmed ? "Request unconfirmed  ·  Back to withdraw"
                    : view.sending ? "Sending request  ·  Back to withdraw"
                    : view.waiting ? "Waiting for private review  ·  Back or Stop to cancel" : "Ask Actuarius"
            }
            MouseArea {
                anchors.fill: parent
                // A new offer, mood or operation gets a new identity, even
                // when it changes back before the pointer is released.
                readonly property var intent: visible && enabled && view.inControl && view.offer
                    ? { offer: view.offer, cancel: view.waiting, mood: view.mood } : null
                property var held: null
                onIntentChanged: held = null
                onPressed: held = intent
                onCanceled: held = null
                onReleased: mouse => {
                    const original = held
                    held = null
                    if (!original || original !== intent || !contains(Qt.point(mouse.x, mouse.y))) return
                    if (original.cancel) view.withdraw()
                    else view.ask(original.mood)
                }
            }
        }
        Text {
            visible: !view.offer
            x: 112; y: 964
            color: "#b7c8df"; font.pixelSize: Appearance.px(25)
            text: (returnHint.running ? "Session ended" : "Actuarius unavailable") + "  ·  OK for offline picks"
        }
        MouseArea {
            x: 1730; y: 55; width: 96; height: 96
            onClicked: view.closed(false)
            Glyph { anchors.centerIn: parent; width: 42; name: "close" }
        }
    }

    Picks {
        id: picks
        color: "#9a050a16"
        cinematic: true
        shelf: view.mood
        anchors.fill: parent
        enabled: view.browsing
        visible: opacity > 0
        opacity: view.browsing ? 1 : 0
        Behavior on opacity { enabled: view.motion; NumberAnimation { duration: 175 } }
        overlay: view.browsing ? ({
            title: view.shelves[view.mood].title,
            text: "Offline picks · Availability unknown",
            components: view.shelves[view.mood].films.map((film, i) => ({
                id: "film" + i, text: film[0], detail: String(film[1]), reason: film[2]
            }))
        }) : null
        onDismissed: view.browsing = false
    }
}
