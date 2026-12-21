import QtQuick
import Quickshell.Io

Rectangle {
    id: viewer
    required property var stateData
    required property bool focused
    signal dismiss()
    signal acceptOffer(string identifier)
    readonly property string phase: stateData?.phase ?? ""
    readonly property bool video: stateData?.video ?? false
    readonly property string offer: phase === "offered" ? stateData.id : ""
    readonly property bool canApprove: !!offer && visible && focused && Window.active
    property bool retry: false
    onOfferChanged: { cancelHold(); retry = false }
    onCanApproveChanged: if (!canApprove) cancelHold()
    function cancelHold() {
        approval.offer = ""
        approval.ready = false
        if (approval.running) approval.running = false
    }
    function decline() {
        cancelHold()
        dismiss()
    }
    function confirm(localKey) {
        if (!canApprove) return
        if (localKey) {
            cancelHold()
            acceptOffer(offer)
        } else if (!approval.pending) {
            retry = false
            approval.offer = offer
            approval.pending = true
            approval.running = true
        }
    }
    Process {
        id: approval
        property string offer: ""
        property bool pending: false
        property bool ready: false
        command: ["visus-share-approval"]
        stdout: SplitParser {
            onRead: line => {
                if (line === "ready" && approval.offer && approval.offer === viewer.offer && viewer.canApprove)
                    approval.ready = true
            }
        }
        onExited: (code, status) => {
            const id = offer
            const accepted = ready && code === 0 && status === 0
            pending = false
            offer = ""
            ready = false
            if (!id || id !== viewer.offer || !viewer.canApprove) return
            if (accepted) viewer.acceptOffer(id)
            else viewer.retry = true
        }
    }
    visible: !!stateData
    color: Appearance.night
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
        width: parent.width * 0.8
        spacing: 28

        component Line: Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Appearance.muted
            font.pixelSize: Appearance.px(32)
        }

        Line {
            color: Appearance.accent
            font.pixelSize: Appearance.px(24)
            font.letterSpacing: 4
            text: viewer.video ? "VISUS    /    VIDEO" : "VISUS    /    PHOTO"
        }
        Line {
            color: "white"
            font.pixelSize: Appearance.px(52)
            font.weight: Font.DemiBold
            text: viewer.video ? (viewer.phase === "waiting" ? "Ready for one MP4" :
                viewer.phase === "offered" ? "Play this video on the TV?" : "Shared video") :
                viewer.phase === "waiting" ? "Ready for one photo" :
                viewer.phase === "offered" ? "Show this photo on the TV?" :
                viewer.phase === "receiving" ? "Receiving   " + viewer.stateData.percent + "%" :
                "Could not display this photo"
        }
        Line {
            visible: viewer.phase === "offered"
            text: visible ? viewer.stateData.sender + "    ·    " + (viewer.video ?
                (viewer.stateData.bytes / 1048576).toFixed(1) + " MiB" :
                viewer.stateData.width + " × " + viewer.stateData.height) : ""
        }
        Rectangle {
            visible: !viewer.video && viewer.phase === "receiving"
            width: parent.width * 0.55
            anchors.horizontalCenter: parent.horizontalCenter
            height: 10
            radius: 5
            color: "#30323d"
            Rectangle {
                height: parent.height
                radius: parent.radius
                width: parent.width * (viewer.stateData?.percent ?? 0) / 100
                color: Appearance.accent
            }
        }
        Line {
            text: viewer.video && viewer.phase === "waiting" ? "Open Apps → Send video on your paired device within 90 seconds." :
                viewer.video && viewer.phase !== "offered" ? "Keep the sender open. OK pauses playback. Back stops it." :
                viewer.phase === "waiting" ? "Open Apps → Send photo on your paired phone within 90 seconds." :
                viewer.phase === "offered" ? (approval.ready ?
                    "Hold OK on the physical G20S for 2–6 seconds, then release." :
                    approval.offer ? "Release OK and wait for the hold prompt…" :
                    viewer.retry ? "No approval. Tap OK to retry, or press F12 on the TV keyboard." :
                    "Tap OK, then wait for the hold prompt. Or press F12 on the TV keyboard.") :
                viewer.phase === "receiving" ? "Keep the phone open until the transfer finishes." :
                "Press Back and try another JPEG or PNG."
        }
        Line {
            visible: viewer.phase !== "showing"
            color: Appearance.accent
            font.pixelSize: Appearance.px(26)
            text: viewer.phase === "offered" ? "Back to decline   ·   Offer expires after 30 seconds" : "Back to cancel"
        }
    }
    MouseArea { anchors.fill: parent; onClicked: viewer.decline() }
}
