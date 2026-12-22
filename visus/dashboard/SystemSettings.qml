import QtQuick
import Quickshell.Io

FocusScope {
    id: view
    required property string category
    required property date now
    required property bool coreOnline
    property bool interrupted: false
    onCoreOnlineChanged: if (!coreOnline) interrupted = true
    signal closed(bool goHome)
    readonly property bool promptActive: !!preview
    signal openWifi()
    signal preferencesChangedByUser(var values)

    readonly property bool displayPage: category === "display"
    readonly property bool networkPage: category === "network"
    property var snapshot: null
    property string notice: ""
    property string mode: ""
    property real outputScale: 1
    property string preview: ""
    readonly property bool editing: displayPage && !!snapshot &&
        (mode !== (snapshot.mode || "") || outputScale !== snapshot.scale)
    property int seconds: 0
    readonly property var rows: makeRows()
    readonly property string unavailable: "Unavailable"

    function request(action, payload) {
        if (client.running) return
        if (action === "setDisplay") {
            if (!coreOnline) { notice = "Waiting for Visus Core"; return }
            interrupted = false
        }
        client.action = action
        client.command = ["visusctl", "system." + action, JSON.stringify(payload || {})]
        client.running = true
    }
    function refresh() {
        request(category === "system" ? "status" : category)
    }
    Component.onCompleted: refresh()
    Timer {
        interval: 4000; running: view.visible && !tester.active && !view.editing && !view.preview; repeat: true
        onTriggered: view.refresh()
    }
    Timer {
        interval: 1000; running: !!view.preview; repeat: true
        onTriggered: {
            if (--view.seconds <= 0) {
                view.preview = ""
                view.notice = "Time expired. Checking the display…"
                view.refresh()
            }
        }
    }
    Process {
        id: client
        property string action
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const result = JSON.parse(this.text)
                    if (!result || result.error || result.ok === false) throw new Error()
                    view.acceptResult(result.result ?? result)
                } catch (_) {
                    view.failed()
                }
            }
        }
        onExited: (code, status) => { if (code !== 0 || status !== 0) view.failed() }
    }
    function failed() {
        notice = displayPage ? "Display request failed. Back to cancel or Enter to retry." : "Status unavailable. Retrying…"
        if (!displayPage || client.action === "display") snapshot = null
    }
    function acceptResult(result) {
        notice = ""
        if (displayPage) {
            mode = result.mode || ""
            outputScale = result.scale
            seconds = result.seconds || 0
            preview = result.preview || ""
            if (client.action === "setDisplay" && !preview) preferencesChangedByUser(result)
        }
        snapshot = result
    }
    function usage(used, total) {
        const gib = 1024 * 1024 * 1024
        return (used / gib).toFixed(1) + " / " + (total / gib).toFixed(1) + " GiB  ·  " + Math.round(100 * used / total) + "%"
    }
    function makeRows() {
        const s = snapshot
        if (networkPage) {
            const devices = [["Wi-Fi", "Manage networks  ›", "wifi"]]
            if (!s) return devices
            devices.push(["Connection", s.state], ["Hostname", s.hostname])
            if (!s.devices.some(d => d.type === "ethernet")) devices.push(["Ethernet", "No adapter detected"])
            for (const device of s.devices) {
                const label = device.type === "ethernet" ? "Ethernet" : "Wi-Fi"
                devices.push([label + "  ·  " + device.name, device.state])
                for (const address of device.addresses)
                    devices.push([address.includes(":") ? "IPv6" : "IPv4", address])
            }
            return devices
        }
        const remoteTest = ["Remote test", "Directions, OK and air mouse  ›", "test"]
        if (!s) return displayPage ? [] : [remoteTest]
        if (!displayPage) return [
            remoteTest,
            ["System", s.hostname + "  ·  " + s.os], ["Kernel", s.kernel], ["Processor", s.cpu],
            ["CPU usage", s.cpuPercent === null ? unavailable : s.cpuPercent + "%"],
            ["CPU temperature", s.cpuTemperature === null ? unavailable : s.cpuTemperature + " °C"],
            ["Memory used", usage(s.ramUsed, s.ramTotal)], ["Storage used  ·  /", usage(s.diskUsed, s.diskTotal)],
            ["Uptime", Math.floor(s.uptime / 3600) + " h  " + Math.floor(s.uptime / 60) % 60 + " min"]
        ]
        return [
            ["Automatic mode", s.canAuto ? "4K60 or Full HD" : unavailable, s.canAuto ? "auto" : ""],
            ["Resolution", mode ? mode.split("@")[0] : s.resolution, "resolution"],
            ["Refresh rate", mode ? mode.split("@")[1] : s.refreshRate.toFixed(2) + " Hz", "rate"],
            ["Display scale", Math.round(outputScale * 100) + "%", "scale"],
            ["Home layout", s.homeLayout === "dock" ? "Dock" : "Classic", "homeLayout"],
            ["Dashboard text", (s.textSize ?? 90) + "%", "textSize"],
            ["Screensaver", s.saver ? s.saver + " min" : "Off", "saver"],
            ["Screen timeout", s.timeout ? s.timeout + " min" : "Never", "timeout"],
            ["Wallpaper", s.wallpaper === "solid" ? "Solid black" : "Aurora", "wallpaper"],
            ["Animations", s.animations ? "On" : "Off", "animations"],
            ["Screensaver music", s.saverMusic === false ? "Clock only" : "Show playing track", "saverMusic"]
        ]
    }
    function cycle(options, value, step) {
        return options[(Math.max(0, options.indexOf(value)) + step + options.length) % options.length]
    }
    function choose(index, step) {
        if (preview || !rows[index]) return
        list.currentIndex = index
        const key = rows[index][2]
        if (!key) return
        if (key === "test") { if (!step) tester.active = true; return }
        if (key === "wifi") { if (!step) openWifi(); return }
        if (client.running) return
        const state = snapshot
        notice = ""
        if (key === "auto") {
            if (!step) request("setDisplay", {mode: "auto"})
        } else if (["resolution", "rate", "scale"].includes(key)) {
            if (!step && mode) {
                request("setDisplay", {output: state.output, mode: mode, scale: outputScale})
            } else if (key === "scale") {
                outputScale = cycle(state.scales, outputScale, step || 1)
            } else {
                const size = mode.split("@")[0]
                const sizes = state.modes.map(m => m.split("@")[0]).filter((v, i, a) => a.indexOf(v) === i)
                if (!sizes.length) { notice = "No advertised modes"; return }
                const next = key === "resolution" ? cycle(sizes, size, step || 1) : size || sizes[0]
                const modes = state.modes.filter(m => m.startsWith(next + "@"))
                const rate = m => Number(m.split("@")[1].slice(0, -2))
                mode = key === "rate" ? cycle(modes, mode, step || 1) :
                    modes.sort((a, b) => Math.abs(rate(a) - 60) - Math.abs(rate(b) - 60))[0]
            }
        } else {
            const payload = {}
            if (key === "homeLayout") payload.homeLayout = state.homeLayout === "dock" ? "classic" : "dock"
            if (key === "textSize") payload.textSize = cycle([80, 90, 100], state.textSize ?? 90, step || 1)
            if (key === "saver") payload.saver = cycle([0, 1, 3, 5, 10, 15], state.saver, step || 1)
            if (key === "timeout") payload.timeout = cycle([0, 5, 10, 15, 30, 60], state.timeout, step || 1)
            if (key === "wallpaper") payload.wallpaper = state.wallpaper === "solid" ? "aurora" : "solid"
            if (key === "animations") payload.animations = !state.animations
            if (key === "saverMusic") payload.saverMusic = state.saverMusic === false
            request("setDisplay", payload)
        }
    }
    function finish(keep) {
        if (!coreOnline || (keep && interrupted)) return
        request(keep ? "confirmDisplay" : "cancelDisplay", {preview: preview})
    }
    Keys.onPressed: event => {
        event.accepted = true
        const back = [Qt.Key_Escape, Qt.Key_Backspace, Qt.Key_Back].includes(event.key)
        const select = [Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(event.key)
        if (event.key === Qt.Key_Home) { closed(true); return }
        if (preview) {
            if (back || (select && !event.isAutoRepeat)) finish(select)
        } else if (back) closed(false)
        else if (event.key === Qt.Key_Down) list.incrementCurrentIndex()
        else if (event.key === Qt.Key_Up) list.decrementCurrentIndex()
        else if (event.isAutoRepeat) return
        else if (select && !snapshot && displayPage) refresh()
        else if (select) choose(list.currentIndex, 0)
        else if (event.key === Qt.Key_Left) choose(list.currentIndex, -1)
        else if (event.key === Qt.Key_Right) choose(list.currentIndex, 1)
    }

    SettingsBackdrop { category: view.category }
    MouseArea { anchors.fill: parent }
    component Caption: Text {
        color: "#edf5ff"; font.pixelSize: Appearance.px(32); textFormat: Text.PlainText; elide: Text.ElideRight
    }
    Glyph { x: 98; y: 80; width: 75; name: view.networkPage ? "network" : view.displayPage ? "auto" : "settings"; tint: Appearance.accent }
    Caption {
        x: 206; y: 74; font.pixelSize: Appearance.px(58); font.weight: Font.DemiBold
        text: view.networkPage ? "Network" : view.displayPage ? "Display" : "System information"
    }
    Caption {
        x: 100; y: 184; width: 1720; color: Appearance.muted
        text: !view.snapshot && !view.notice ? "Checking…" : ""
    }
    // Only the saved layout and wallpaper. Mode changes still use the
    // separate timed confirmation over the actual display.
    Item {
        visible: view.displayPage && !!view.snapshot
        x: 90; y: 310; width: 588; height: 355
        Rectangle {
            anchors.fill: parent; radius: 22; color: "#050812"; border.width: 3; border.color: "#739bafde"
            Image {
                anchors.fill: parent; anchors.margins: 12
                fillMode: Image.PreserveAspectCrop
                source: view.snapshot?.wallpaper === "aurora" ? "aurora.jpg" : ""
            }
            Caption {
                x: 53; y: 85; text: Qt.formatTime(view.now, "HH:mm")
                font.pixelSize: Appearance.px(58); font.weight: Font.Light
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; y: 252; spacing: 9
                readonly property bool dock: view.snapshot?.homeLayout === "dock"
                Repeater {
                    model: parent.dock ? 9 : 4
                    Rectangle {
                        required property int index
                        width: parent.dock ? 46 : 110; height: 43; radius: 10
                        color: index ? "#ab34425c" : Appearance.accent
                        border.color: "#4bffffff"
                    }
                }
            }
        }
        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: 355; width: 94; height: 24; color: "#495670" }
        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: 377; width: 224; height: 6; radius: 3; color: "#8394ae" }
        Caption {
            anchors.horizontalCenter: parent.horizontalCenter; y: 418; width: parent.width
            horizontalAlignment: Text.AlignHCenter; color: Appearance.muted
            text: view.snapshot?.output ?? ""
        }
    }
    ListView {
        id: list
        x: view.displayPage ? 744 : 80; y: 206; width: 1840 - x; height: 732; clip: true; spacing: 12
        model: view.rows.length
        delegate: Panel {
            required property int index
            readonly property var entry: view.rows[index] || []
            width: list.width; height: 81; scale: 1
            radius: 21
            highlighted: ListView.isCurrentItem && !view.preview
            Caption {
                x: 38; width: 495; anchors.verticalCenter: parent.verticalCenter
                text: entry[0] || ""; font.weight: Font.Medium
            }
            Caption {
                x: 550; width: parent.width - x - 40; anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignRight
                text: entry[1] || ""; color: highlighted ? "white" : Appearance.muted
            }
            MouseArea { anchors.fill: parent; onClicked: view.choose(index, 0) }
        }
    }
    Caption {
        x: 95; y: 951; width: 1720; color: Appearance.accent; font.pixelSize: Appearance.px(26)
        text: view.notice || (view.displayPage && client.running && client.action !== "display" ? "Checking display…" :
              view.displayPage && ["resolution", "rate", "scale"].includes(view.rows[list.currentIndex]?.[2])
              ? "← →   Adjust      OK   Preview" : "")
    }
    Loader {
        id: tester
        anchors.fill: parent
        active: false
        focus: active
        sourceComponent: RemoteTest {
            onFinished: {
                tester.active = false
                view.forceActiveFocus()
            }
        }
        onLoaded: item.forceActiveFocus()
    }
    Rectangle {
        anchors.fill: parent; color: "#cc030915"; visible: !!view.preview
        MouseArea { anchors.fill: parent }
        Panel {
            x: 300; y: 390; width: 1320; height: 300
            Caption {
                x: 60; y: 58; font.pixelSize: Appearance.px(46); font.bold: true
                text: view.interrupted ? "Display preview interrupted" : "Keep these display settings?"
            }
            Caption {
                x: 60; y: 172; color: Appearance.accent
                text: !view.coreOnline ? "Waiting for Visus Core" :
                      view.interrupted ? "Back   Revert and try again" :
                      "OK   Keep      Back   Revert      Reverting in " + view.seconds + " s"
            }
        }
    }
}
