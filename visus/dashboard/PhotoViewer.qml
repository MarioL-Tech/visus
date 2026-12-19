import QtQuick

Rectangle {
    id: viewer
    required property var stateData
    signal dismiss()
    readonly property string phase: stateData?.phase ?? ""
    visible: !!stateData
    color: phase === "showing" ? "#030609" : "#dc060f1e"
    Image {
        id: image
        anchors.fill: parent
        source: viewer.stateData?.source ?? ""
        fillMode: Image.PreserveAspectFit
        cache: false
        asynchronous: true
    }
    Column {
        visible: viewer.phase !== "showing" || image.status === Image.Error
        anchors.centerIn: parent
        spacing: 26
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            color: "#b5dfff"
            font.pixelSize: Appearance.px(28)
            text: "VISUS    /    PHOTO"
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            color: "white"; font.pixelSize: Appearance.px(56)
            text: viewer.phase === "waiting" ? "Ready for one photo" :
                viewer.phase === "offered" ? "Show this photo on the TV?" :
                viewer.phase === "receiving" ? "Receiving   " + viewer.stateData.percent + "%" :
                "Could not display this photo"
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            color: "#d0e7ff"; font.pixelSize: Appearance.px(32)
            textFormat: Text.PlainText
            text: viewer.phase === "waiting" ? "On your paired phone, open Apps → Send photo within 90 seconds." :
                viewer.phase === "offered" ? viewer.stateData.sender + "    ·    " + viewer.stateData.width +
                    " × " + viewer.stateData.height + "    ·    Press F12 on the TV keyboard to accept within 30 seconds" :
                "Keep the phone open until the transfer finishes."
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            color: "#9cb4cd"; font.pixelSize: Appearance.px(26)
            text: "Back to cancel"
        }
    }
    MouseArea { anchors.fill: parent; onClicked: viewer.dismiss() }
}
