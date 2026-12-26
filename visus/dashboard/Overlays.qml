import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

// Only receives validated overlay.status snapshots, never executable content.
PanelWindow {
    id: osd
    signal action(string name, var data)
    // A local confirmation can start before Core sees the next key.
    required property bool promptActive
    onPromptActiveChanged: if (promptActive && current) dismiss()
    property var current: null
    property string volume: ""
    property string appName: ""
    property var handset: []
    property var target: []
    readonly property bool chrome: handset.length === 1 && (handset[0] === "field" || handset[0] === "address")
    readonly property bool picking: current?.type === "picks"
    readonly property bool sidebar: handset.length > 0 && !chrome
    readonly property bool interactive: current?.focus ?? false
    readonly property string placement: current?.position ?? "top-right"
    readonly property string kind: current?.type ?? "system"
    readonly property var labels: ({ system: "System", volume: "Volume", network: "Network",
        media: "Now playing", ha: "Smart Home", confirmation: "Confirm", ui: "Interactive", picks: "For you" })
    readonly property var icons: ({ system: "settings", volume: "mute", network: "network",
        media: "play", ha: "home", confirmation: "apps", ui: "apps", picks: "film" })
    property var rows: []
    property int selected: -1
    property int columnIndex: 0

    visible: current !== null
    color: "transparent"
    anchors { left: true; top: true; right: true; bottom: true }
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.namespace: "visus-overlay"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: interactive ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
    mask: Region { item: osd.picking ? picks : osd.chrome ? chromeBoard : osd.sidebar ? drawer : osd.interactive ? panel : null }

    // Load only the packaged clock. Failure disables Core Picks, not the
    // rest of the dashboard or the separate offline Ask AI component.
    readonly property var picksClock: {
        const path = Quickshell.env("VISUS_PICKS_CLOCK")
        if (!path) return null
        const clock = Qt.createComponent("file://" + path + "/Clock.qml", Component.PreferSynchronous)
        return clock.status === Component.Ready ? clock.createObject(osd) : null
    }
    // Keep only the identity and original cutoff across watch reconnects.
    property var lease: null
    function livePicks() {
        if (!picking) return false
        const now = picksClock?.nowMs() ?? -1
        if (Number.isSafeInteger(now) && now >= 0 && now < lease.until) return true
        lease.until = 0
        sync(null)
        return false
    }
    function sync(snapshot) {
        const next = snapshot?.overlay ?? null
        if (!next) {
            const retired = snapshot?.retiredPicks
            if (retired) {
                if (lease?.id !== retired.id || lease.revision > retired.revision) return
                lease = {id: retired.id, revision: retired.revision, until: 0}
                if (!picking) return
            }
            expiry.stop()
            draft.clear()
            target = []
            handset = []
            current = null
            rows = []
            return
        }
        if (picking) livePicks()
        if (next.type === "picks") {
            const until = snapshot.picksUntilBootMs
            const now = picksClock?.nowMs() ?? -1
            const known = lease?.id === next.id
            if (known && next.revision < lease.revision) return
            const sameRevision = known && next.revision === lease.revision
            if (!Number.isSafeInteger(now) || now < 0 || !Number.isSafeInteger(until) ||
                    until <= now || !Number.isInteger(next.duration) || until - now > next.duration ||
                    (sameRevision && until !== lease.until)) {
                if (known && picking) {
                    lease.until = 0
                    sync(null)
                }
                return
            }
            if (!sameRevision) lease = {id: next.id, revision: next.revision, until}
        }
        if (promptActive) {
            // Discard the matching revision, never defer a panel until after OK.
            if (next.type === "picks") lease.until = 0
            action("overlay.dismiss", {id: next.id, revision: next.revision})
            return
        }
        // Status polling must not keep an overlay alive or reset navigation.
        if (next.id === current?.id && next.revision <= current.revision) return
        const same = next.id === current?.id
        draft.clear()
        target = snapshot.target ?? []
        handset = snapshot.handset ?? []
        const result = []
        for (const item of next.components) {
            if (item.kind === "grid" || item.kind === "list") {
                const stride = item.kind === "grid" && !sidebar ? 2 : 1
                for (let i = 0; i < item.items.length; i += stride)
                    result.push({ item, choices: item.items.slice(i, i + stride), start: i, control: next.focus })
            } else {
                result.push({ item, choices: [item.text ?? ""],
                              control: ["button", "slider", "recommendation"].includes(item.kind) })
            }
        }
        if (next.type === "confirmation")
            result.push({ item: { id: "decision", kind: "decision" }, choices: ["Cancel", "Confirm"], control: true })
        const keep = same && next.type !== "confirmation" && result[selected]?.control
                  && result[selected].item.id === rows[selected]?.item.id
        selected = keep ? selected : result.findIndex(row => row.control)
        columnIndex = keep ? Math.min(columnIndex, result[selected].choices.length - 1) : 0
        rows = result
        current = next
        expiry.stop()
        if (next.type !== "picks") {
            expiry.interval = next.remainingMs
            expiry.restart()
        }
    }
    function signInOK(id) {
        if (!interactive || current?.id !== id || promptActive) return
        if (chrome && handset[0] === "field") chromeBoard.choose(chromeBoard.selected)
        else if (sidebar) activate(0)
    }
    function identity() {
        return { id: current.id, revision: current.revision }
    }
    function dismiss() {
        if (picking && !livePicks()) return
        const data = identity()
        if (picking) lease.until = 0
        sync(null) // Never trap input if the service is unreachable.
        action("overlay.dismiss", data)
    }
    function activate(delta) {
        const row = rows[selected]
        if (!row?.control) return
        const data = identity()
        data.component = row.item.id
        switch (row.item.kind) {
        case "slider":
            data.value = Math.max(0, Math.min(100, row.item.value + delta * 5))
            break
        case "decision":
            data.value = columnIndex === 1
            sync(null)
            break
        case "list": case "grid": data.value = row.start + columnIndex; break
        }
        action("overlay.event", data)
    }
    function move(dx, dy) {
        if (selected < 0) return
        if (sidebar && dx) dy = dx
        if (dx && rows[selected].item.kind === "slider") {
            activate(dx)
            return
        }
        if (dy) {
            for (let i = selected + dy; i >= 0 && i < rows.length; i += dy) {
                if (rows[i].control) { selected = i; break }
            }
        }
        columnIndex = Math.max(0, Math.min(rows[selected].choices.length - 1, columnIndex + dx))
    }
    Timer { id: expiry; onTriggered: osd.sync(null) }
    // The timer is only a wake-up. Its own clock may pause during suspend.
    Timer { running: osd.picking; interval: 50; repeat: true; onTriggered: osd.livePicks() }
    // The local draft never enters a Visus event, Core request or argv.
    TextInput {
        id: draft
        visible: false
        echoMode: TextInput.Password
        maximumLength: 512
    }
    Process {
        id: insert
        onExited: (code, status) => {
            if (code !== 0 || status !== 0)
                osd.action("notification.show", {text: "Check Chrome focus and try again"})
        }
    }

    component Label: Text {
        textFormat: Text.PlainText
        color: "#f6f9ff"
        font.pixelSize: Appearance.px(28)
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    component Meter: Rectangle {
        required property int percent
        radius: 5; height: 10; color: "#353741"
        Rectangle {
            height: parent.height; radius: 5
            width: parent.width * parent.percent / 100
            color: Appearance.accent
        }
    }
    Item {
        width: 1920; height: 1080
        anchors.centerIn: parent
        scale: Math.min(osd.width / width, osd.height / height)
        focus: true
        Keys.onPressed: event => {
            if (!osd.interactive) return
            if (osd.picking) {
                event.accepted = true
                picks.keyPress(event)
                return
            }
            if (osd.chrome) {
                event.accepted = true
                chromeBoard.keyPress(event)
                return
            }
            switch (event.key) {
            case Qt.Key_Home: osd.dismiss(); break
            case Qt.Key_Backspace: case Qt.Key_Escape: case Qt.Key_Back:
                if (osd.handset[0] === "menu") {
                    osd.selected = 0
                    osd.activate(0)
                } else osd.dismiss()
                break
            case Qt.Key_Left: osd.move(-1, 0); break
            case Qt.Key_Right: osd.move(1, 0); break
            case Qt.Key_Up: osd.move(0, -1); break
            case Qt.Key_Down: osd.move(0, 1); break
            case Qt.Key_Select: case Qt.Key_Enter: case Qt.Key_Return:
                if (!event.isAutoRepeat) osd.activate(0)
                break
            default: return
            }
            event.accepted = true
        }
        Rectangle {
            visible: osd.sidebar
            anchors.fill: parent
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: "#14050a10" }
                GradientStop { position: 1; color: "#c0050608" }
            }
        }
        Picks {
            id: picks
            anchors.fill: parent
            visible: osd.picking
            overlay: osd.picking ? osd.current : null
            acceptsInput: () => osd.livePicks()
            onDismissed: osd.dismiss()
            onSelected: component => {
                if (!osd.livePicks()) return
                const data = osd.identity()
                data.component = component
                osd.action("overlay.event", data)
            }
        }
        SecretKeyboard {
            id: chromeBoard
            field: draft
            extended: true
            chrome: true
            address: osd.handset[0] === "address"
            visible: osd.chrome
            onFinished: {
                if (draft.length && !insert.running && osd.target.length === 2) {
                    insert.command = ["visus-browser-input", osd.handset[0], ...osd.target]
                    insert.stdinEnabled = true
                    insert.running = true
                    insert.write(draft.text)
                    insert.stdinEnabled = false
                }
                osd.dismiss()
            }
        }
        QuickSidebar {
            id: drawer
            visible: osd.sidebar
            buttons: osd.handset
            rows: osd.rows
            selected: osd.selected
            volume: osd.volume
            appName: osd.appName
            onChosen: index => { osd.selected = index; osd.activate(0) }
            onClosed: osd.dismiss()
        }
        Panel {
            id: panel
            visible: !osd.sidebar && !osd.chrome && !osd.picking
            width: osd.rows.length ? 890 : 610
            height: contents.height + 64
            x: osd.placement === "center" ? (parent.width - width) / 2 : osd.placement.endsWith("left") ? 60 : parent.width - width - 60
            y: osd.placement === "center" ? (parent.height - height) / 2 : osd.placement.startsWith("top") ? 60 : parent.height - height - 60
            border.color: "#3dffffff"
            Column {
                id: contents
                x: 32; y: 32; width: parent.width - 64; spacing: 16
                Row {
                    spacing: 16
                    Glyph { width: 38; name: osd.icons[osd.kind]; tint: Appearance.accent }
                    Label {
                        width: contents.width - 54; height: 38
                        text: osd.current?.title ?? osd.labels[osd.kind]
                        color: Appearance.accent; font.bold: true
                    }
                }
                Label {
                    text: osd.current?.text ?? ""
                    visible: text.length > 0
                    width: parent.width; maximumLineCount: 3; wrapMode: Text.Wrap
                    font.pixelSize: Appearance.px(32)
                }
                Meter { visible: osd.current?.value !== undefined; percent: osd.current?.value ?? 0; width: parent.width }
                Repeater {
                    model: osd.rows
                    Row {
                        id: line
                        required property int index
                        required property var modelData
                        readonly property var entry: modelData.item
                        width: contents.width; height: 86; spacing: 18
                        Repeater {
                            model: line.modelData.choices
                            Panel {
                                id: tile
                                required property int index
                                required property string modelData
                                readonly property bool meter: ["slider", "progress"].includes(line.entry.kind)
                                readonly property bool artwork: ["image", "recommendation"].includes(line.entry.kind)
                                width: (line.width + 18) / line.modelData.choices.length - 18
                                height: line.height; radius: 18
                                highlighted: osd.selected === line.index && osd.columnIndex === index
                                Item {
                                    id: art
                                    visible: tile.artwork
                                    width: line.entry.kind === "image" ? tile.width - 24 : 112
                                    x: 12; y: 6; height: 74
                                    Image {
                                        anchors.fill: parent
                                        source: line.entry.asset === "aurora" ? "aurora.jpg" : ""
                                        fillMode: Image.PreserveAspectCrop; clip: true
                                    }
                                    Glyph {
                                        visible: line.entry.asset !== "aurora"
                                        anchors.centerIn: parent; width: 54; tint: Appearance.accent
                                        name: line.entry.asset === "jellyfin" ? "jellyfin" : line.entry.asset === "music" ? "note" : "film"
                                    }
                                }
                                Label {
                                    id: caption
                                    x: tile.artwork ? art.width + 30 : 20
                                    width: Math.max(0, tile.width - x - (tile.meter ? 130 : 20))
                                    height: line.entry.detail || tile.meter ? 50 : tile.height
                                    text: tile.modelData
                                    wrapMode: Text.Wrap; maximumLineCount: height < 60 ? 1 : 2
                                }
                                Label {
                                    x: caption.x; y: 46; width: caption.width
                                    text: line.entry.detail ?? ""; color: "#c9daf1"; font.pixelSize: Appearance.px(23)
                                }
                                Label {
                                    x: tile.width - 120; width: 100; height: 50
                                    horizontalAlignment: Text.AlignRight
                                    text: tile.meter ? line.entry.value + "%" : ""
                                }
                                Meter {
                                    visible: tile.meter; x: 20; y: 58; width: tile.width - 40
                                    percent: line.entry.value ?? 0
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    enabled: line.modelData.control
                                    onClicked: mouse => {
                                        osd.selected = line.index
                                        osd.columnIndex = tile.index
                                        osd.activate(tile.meter ? (mouse.x < width / 2 ? -1 : 1) : 0)
                                    }
                                }
                            }
                        }
                    }
                }
                Label {
                    visible: osd.interactive
                    width: parent.width; color: "#b3c9e6"; font.pixelSize: Appearance.px(23)
                    text: osd.rows[osd.selected]?.item.kind === "slider" ? "Left / Right   Adjust     ·     Back   Close" : "Back   Close"
                    MouseArea { anchors.fill: parent; onClicked: osd.dismiss() }
                }
            }
        }
    }
}
