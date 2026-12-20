import QtQuick

// Non-secret search text or a server address. The caller handles review
// and authorization. Never forward the draft as an overlay event.
Rectangle {
    id: board
    signal submit(string text)
    signal cancel()
    property bool addressMode: false
    property bool capitals: false
    property string query: ""
    property int selected: 10
    readonly property int limit: addressMode ? 512 : 128
    readonly property string letters: "qwertzuiopasdfghjklyxcvbnm"
    readonly property var keys: addressMode
        ? ["https://", "http://", ".", ":", "/", "-", "_", "~", "[", "]"]
            .concat(("1234567890" + (capitals ? letters.toUpperCase() : letters)).split(""))
            .concat(["Shift", "Erase", "Clear", "Done"])
        : ("1234567890" + "qwertzuiop" + "asdfghjklö" + "yxcvbnmüäß").split("")
            .concat(["-", ".", ":", "'", "&", "/", "Space", "Erase", "Clear", "Type"])

    width: 1260; height: 650; radius: 25
    color: "#fc101116"; border.color: "#42bfeaff"
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom; anchors.bottomMargin: 48
    onVisibleChanged: { query = ""; capitals = false; selected = addressMode ? 0 : 10 }

    function choose(index) {
        selected = index
        const key = keys[index]
        if (key === "Type") {
            if (query.length) submit(query)
        } else if (key === "Done") submit(query)
        else if (key === "Shift") capitals = !capitals
        else if (addressMode && (key === "https://" || key === "http://")) {
            const updated = key + query.replace(/^https?:\/\//i, "")
            if (updated.length <= limit) query = updated
        }
        else if (key === "Clear") query = ""
        else if (key === "Erase") query = query.slice(0, -1)
        else {
            const addition = key === "Space" ? " " : key
            if (query.length + addition.length <= limit) query += addition
        }
    }
    function keyPress(event) {
        switch (event.key) {
        case Qt.Key_Left: if (selected % 10) selected--; break
        case Qt.Key_Right: if (selected % 10 !== 9) selected++; break
        case Qt.Key_Up: if (selected >= 10) selected -= 10; break
        case Qt.Key_Down: if (selected < 40) selected += 10; break
        case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Select:
            if (!event.isAutoRepeat) choose(selected)
            break
        case Qt.Key_Backspace: query = query.slice(0, -1); break
        case Qt.Key_Back: case Qt.Key_Escape: case Qt.Key_Home: cancel(); break
        default:
            if (event.text.length === 1 && event.text >= " " && query.length < limit)
                query += event.text
        }
    }

    Text {
        x: 46; y: 30; color: "#bed7ec"; font.pixelSize: Appearance.px(26)
        text: board.addressMode ? "Done   Review address       Back   Discard edits       No credentials or tokens" :
              "Focus the site's search field first. Type inserts text; OK searches after the keyboard closes."
    }
    Text {
        x: 46; y: 86; width: 1150; textFormat: Text.PlainText
        text: board.query || (board.addressMode ? "Server address" : "Search text · not for passwords")
        color: board.query ? "white" : "#92a7bd"
        elide: Text.ElideLeft; font.pixelSize: Appearance.px(42)
    }
    Grid {
        x: 44; y: 172; columns: 10; spacing: 10
        Repeater {
            model: board.keys
            Rectangle {
                required property string modelData
                required property int index
                readonly property bool chosen: board.selected === index
                width: 108; height: 78; radius: 12
                color: chosen ? Appearance.accent : index === 49 ? "#205045" : "#242630"
                Text {
                    anchors.centerIn: parent
                    width: parent.width - 12; horizontalAlignment: Text.AlignHCenter
                    text: modelData === "Shift" && board.capitals ? "abc" : modelData
                    textFormat: Text.PlainText
                    fontSizeMode: Text.HorizontalFit; minimumPixelSize: 18
                    font.pixelSize: Appearance.px(modelData.length > 5 ? 23 : index >= 46 ? 26 : 34)
                    color: chosen ? "#102237" : "white"
                }
                MouseArea { anchors.fill: parent; onClicked: board.choose(index) }
            }
        }
    }
}
