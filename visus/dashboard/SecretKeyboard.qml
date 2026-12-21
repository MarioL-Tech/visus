import QtQuick

// Edit only the existing masked input. No secret string in the keyboard,
// its signals, process arguments, history, clipboard or overlay payloads.
Rectangle {
    id: board
    required property TextInput field
    signal finished()
    property int selected: 10
    property bool capitals: false
    property bool extended: false
    property bool chrome: false
    property bool address: false
    property bool symbols: false
    readonly property string letters: "qwertzuiopasdfghjklyxcvbnm"
    readonly property string punctuation: "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~äöüßÄÖÜ€"
    readonly property var labels: {
        const alphabet = "1234567890" + (capitals ? letters.toUpperCase() : letters) + (address ? "./:-" : "._~-")
        const keys = (extended && symbols ? punctuation : alphabet).split("")
        if (extended) keys.push(symbols ? "ABC" : "#+=", "Space")
        keys.push(capitals ? "abc" : "Shift", "Erase", "Clear", "Done")
        if (address) keys.push("https://", "www.", ".com", ".at")
        return keys
    }
    // Keep the upper 60% of the page visible while typing into Chrome.
    readonly property bool compact: chrome && !address
    width: compact ? 1060 : 1260
    height: compact ? 400 : 650
    radius: 25
    color: "#fc101116"; border.color: "#42bfeaff"
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom; anchors.bottomMargin: compact ? 24 : 48
    onVisibleChanged: { selected = 10; capitals = false; symbols = false }

    function erase() {
        if (field.length) field.remove(field.length - 1, field.length)
    }
    function choose(index) {
        if (!visible || field.echoMode !== TextInput.Password) return
        selected = index
        const label = labels[index]
        if (label === "Done") finished()
        else if (label === "Shift" || label === "abc") { symbols = false; capitals = !capitals }
        else if (label === "#+=" || label === "ABC") symbols = !symbols
        else if (label === "Erase") erase()
        else if (label === "Clear") field.clear()
        else if (address && label === "https://") {
            if (!field.length) field.insert(0, label)
        } else {
            const value = label === "Space" ? " " : label
            if (field.length + value.length <= field.maximumLength) field.insert(field.length, value)
        }
    }
    function keyPress(event) {
        switch (event.key) {
        case Qt.Key_Left: if (selected % 10) selected--; break
        case Qt.Key_Right: if (selected % 10 < 9 && selected + 1 < labels.length) selected++; break
        case Qt.Key_Up: if (selected >= 10) selected -= 10; break
        case Qt.Key_Down: if (selected < 40) selected = Math.min(labels.length - 1, selected + 10); break
        case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Select:
            if (!event.isAutoRepeat) choose(selected)
            break
        case Qt.Key_Backspace: erase(); break
        case Qt.Key_Back: case Qt.Key_Escape:
            field.clear()
            finished()
            break
        }
    }

    MouseArea { anchors.fill: parent }
    Text {
        x: board.compact ? 24 : 46; y: board.compact ? 0 : 30
        width: board.compact ? board.width - 290 : board.width - 92
        height: board.compact ? 64 : 48
        verticalAlignment: Text.AlignVCenter
        fontSizeMode: Text.HorizontalFit; minimumPixelSize: 18
        color: "#bed7ec"; font.pixelSize: Appearance.px(26)
        text: board.compact ? "Keys visible   ·   Done inserts   ·   Back cancels" :
              board.address ? "Address or search   ·   Back cancels. Done fills Chrome. Review before OK." :
              "Selected keys are visible to people nearby. Done returns to review. Back clears the field."
    }
    Text {
        x: board.compact ? board.width - 254 : 46; y: board.compact ? 0 : 86
        width: board.compact ? 230 : 1160; height: board.compact ? 64 : 60
        horizontalAlignment: board.compact ? Text.AlignRight : Text.AlignLeft
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideLeft; textFormat: Text.PlainText; color: "white"
        font.pixelSize: Appearance.px(board.compact ? 24 : 38)
        text: board.address ? (board.field.text || "Enter a website or search terms") : board.field.length + (board.field.length === 1 ? " character" : " characters")
    }
    Grid {
        x: board.compact ? 24 : 44; y: board.compact ? 64 : 172
        columns: 10; spacing: board.compact ? 8 : 10
        Repeater {
            model: board.labels
            Rectangle {
                required property string modelData
                required property int index
                readonly property bool chosen: board.selected === index
                width: board.compact ? 94 : 108; height: board.compact ? 56 : 78; radius: 12
                color: chosen ? Appearance.accent : modelData === "Done" ? "#205045" : "#242630"
                Text {
                    anchors.centerIn: parent
                    width: parent.width - 8; horizontalAlignment: Text.AlignHCenter
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: 18
                    text: modelData; font.pixelSize: Appearance.px(modelData.length > 1 ? 26 : 34)
                    color: chosen ? "#102237" : "white"
                }
                MouseArea { anchors.fill: parent; onClicked: board.choose(index) }
            }
        }
    }
}
