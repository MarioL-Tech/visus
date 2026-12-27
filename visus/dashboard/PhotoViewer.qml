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
    readonly property bool mirroring: stateData?.screen ?? false
    readonly property string offer: phase === "offered" ? (stateData?.id ?? "") : ""
    readonly property bool canApprove: !!offer && visible && focused && Window.active
    property Process approval: null
    property bool retry: false
    onOfferChanged: { cancelHold(); retry = false }
    onCanApproveChanged: if (!canApprove) cancelHold()
    function cancelHold() {
        const client = approval
        if (!client) return
        // Retire ownership first, even if the process hasn't started yet.
        approval = null
        client.startup.stop()
        client.running = false
        client.destroy()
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
        } else if (!approval) {
            const client = shareClient.createObject(viewer, { identifier: offer })
            if (!client) { retry = true; return }
            retry = false
            approval = client
            client.startup.start()
            client.running = true
        }
    }
    Component {
        id: shareClient
        Process {
            id: check
            required property string identifier
            property bool launched: false
            property bool ready: false
            command: ["visus-share-approval"]

            function current() {
                return viewer.approval === check && viewer.offer === identifier && viewer.canApprove
            }
            function finish(accepted) {
                if (!current()) return
                viewer.cancelHold()
                if (accepted) viewer.acceptOffer(identifier)
                else viewer.retry = true
            }

            // Failed exec may emit neither started nor exited. Once started,
            // leave the receiver's readiness and physical hold deadlines alone.
            property Timer startup: Timer {
                interval: 5000
                onTriggered: if (!check.launched) check.finish(false)
            }
            onStarted: {
                if (!current()) return
                launched = true
                startup.stop()
            }
            stdout: SplitParser {
                onRead: line => {
                    if (line === "ready" && check.current()) check.ready = true
                }
            }
            onExited: (code, status) => finish(ready && code === 0 && status === 0)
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
        retainWhileLoading: viewer.mirroring && viewer.phase === "live"
    }
    Column {
        visible: !["showing", "live"].includes(viewer.phase) || image.status === Image.Error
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
            text: viewer.mirroring ? "VISUS    /    SCREEN" : viewer.video ? "VISUS    /    VIDEO" : "VISUS    /    PHOTO"
        }
        Line {
            color: "white"
            font.pixelSize: Appearance.px(52)
            font.weight: Font.DemiBold
            text: viewer.mirroring ? (viewer.phase === "waiting" ? "Ready for a computer screen" :
                viewer.phase === "offered" ? "Show a live screen for up to 15 minutes?" :
                viewer.phase === "live" ? "Could not display this screen" : "Choose what to share on your computer") :
                viewer.video ? (viewer.phase === "waiting" ? "Ready for one MP4" :
                viewer.phase === "offered" ? "Play this video on the TV?" : "Shared video") :
                viewer.phase === "waiting" ? "Ready for one photo" :
                viewer.phase === "offered" ? "Show this photo on the TV?" :
                viewer.phase === "receiving" ? "Receiving   " + (viewer.stateData?.percent ?? 0) + "%" :
                "Could not display this photo"
        }
        Line {
            visible: viewer.phase === "offered"
            text: visible && viewer.stateData ? viewer.stateData.sender + "    ·    " + (viewer.mirroring ? "Live · No audio" : viewer.video ?
                (viewer.stateData.bytes / 1048576).toFixed(1) + " MiB" :
                viewer.stateData.width + " × " + viewer.stateData.height) : ""
        }
        Rectangle {
            visible: !viewer.mirroring && !viewer.video && viewer.phase === "receiving"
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
            text: viewer.mirroring && viewer.phase === "waiting" ? "Click Share screen on your paired computer within 90 seconds." :
                viewer.mirroring && viewer.phase !== "offered" ? "Back stops sharing. No audio is sent." :
                viewer.video && viewer.phase === "waiting" ? "Open Apps → Send video on your paired device within 90 seconds." :
                viewer.video && viewer.phase !== "offered" ? "Keep the sender open. OK pauses playback. Back stops it." :
                viewer.phase === "waiting" ? "Open Apps → Send photo on your paired phone within 90 seconds." :
                viewer.phase === "offered" ? (viewer.approval?.ready ?
                    "Hold OK on the physical G20S for 2–6 seconds, then release." :
                    viewer.approval ? "Release OK and wait for the hold prompt…" :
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
    Rectangle {
        visible: viewer.mirroring && viewer.phase === "live"
        anchors { right: parent.right; top: parent.top; margins: 32 }
        color: "#b02138"; radius: 12
        width: badge.width + 36; height: badge.height + 20
        Text {
            id: badge
            anchors.centerIn: parent
            text: "LIVE SCREEN   ·   Back to stop"
            color: "white"; font.pixelSize: Appearance.px(24); font.bold: true
        }
    }
    MouseArea { anchors.fill: parent; onClicked: viewer.decline() }
}
