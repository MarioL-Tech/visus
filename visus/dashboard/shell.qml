import QtQuick
import Qt.labs.folderlistmodel
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Services.Notifications
import Quickshell.Services.Pipewire
import Quickshell.Services.Mpris

ShellRoot {
    id: root

    property string page: "home"
    property int selected: 0
    property string message: ""
    property string network: "Checking network…"
    property string volume: "Checking audio…"
    property date now: new Date()
    property string pendingPower: ""
    property bool localKeyRequired: true

    // Focus rows: top navigation, page content, shortcuts/audio, power.
    property int row: 1
    property string returnPage: "home"
    readonly property bool home: page === "home"
    readonly property bool dock: home && Appearance.homeLayout === "dock"
    property int dockIndex: 0
    property int preferredColumn: -1
    property int homeChoice: 0
    property int settingsChoice: 0
    property int tabReturn: 0
    readonly property var dockEntries: shortcuts.concat([
        {title: "Apps", action: "apps"},
        {title: "Smart Home", action: "smart"},
        {title: "Settings", action: "settings"}
    ])
    function chooseDock(index) {
        row = 1
        dockIndex = index
        activate(dockEntries[index].action)
    }
    readonly property bool connected: network.startsWith("connected")
    readonly property bool muted: volume.indexOf("muted") >= 0
    readonly property string greeting: now.getHours() < 12 ? "Good morning" : now.getHours() < 18 ? "Good afternoon" : "Good evening"
    readonly property var homeTiles: [
        { title: "Watch", detail: "Your videos", action: "Videos" },
        { title: "Listen", detail: "Your music", action: "Music" },
        { title: "Apps", detail: "Streaming & local files", action: "apps" },
        { title: "Settings", detail: "Wi-Fi, sound & more", action: "settings" }
    ]
    readonly property var tabs: [{ title: "Home", action: "home" }].concat(homeTiles, [{title:"Smart Home", action:"smart"}])
    readonly property var catalog: [
        { title: "Jellyfin", detail: "Your server", accent: "#c594ff", action: "jellyfin" },
        { title: "YouTube", detail: "TV interface", accent: "#ff616b", action: "youtube" },
        { title: "Netflix", detail: "Films & series", accent: "#ff4767", action: "netflix" },
        { title: "Prime Video", detail: "Amazon", accent: "#42bfff", action: "prime" },
        { title: "Disney+", detail: "Films & series", accent: "#689aff", action: "disney" },
        { title: "Spotify", detail: "Music", accent: "#45e99a", action: "spotify" },
        { title: "Joyn", detail: "Live TV & series", accent: "#92deff", action: "joyn" },
        { title: "Chrome Browser", detail: "Web & search", accent: "#79d7ff", action: "browser" },
        { title: "Videos", detail: "Local files", icon: "film", accent: "#67cbff", action: "Videos" },
        { title: "Music", detail: "Local files", icon: "note", accent: "#c59bff", action: "Music" }
    ]
    property var pinned: catalog.slice(0, 6).map(app => app.action)
    readonly property var shortcuts: pinned.map(id => catalog.find(app => app.action === id))
    readonly property var volumeKeys: ["down", "mute", "up"]
    readonly property var quickActions: shortcuts.map(s => s.action).concat(volumeKeys)
    readonly property var appTiles: catalog.concat([
        {title:"Receive photo", detail:"Paired phone", action:"photo", icon:"remote"},
        {title:"Receive video", detail:"Paired device · MP4", action:"video", icon:"film"},
        {title:"Quick launch", detail:"Edit shortcuts", action:"edit", icon:"settings"},
        {title:"Receive screen", detail:"Paired PC · Silent", action:"screen", icon:"remote"},
        {title:"Ask AI", detail:"Offline film picks", action:"assistant", icon:"spark", accent:"#b7acff"}
    ])
    readonly property var settingsTiles: [
        { title: "Display", detail: "Mode & appearance", action: "display" },
        { title: "Audio", detail: volume, action: "audio", icon: "mute" },
        { title: "Network", detail: "Wi-Fi & Ethernet", action: "network" },
        { title: "Bluetooth", detail: "Pair & manage devices", action: "bluetooth" },
        { title: "Applications", detail: "Servers & sign-ins", action: "clients", icon: "apps" },
        { title: "Phone remote", detail: "Pair & revoke", action: "remote" },
        { title: "System", detail: "Hardware & usage", action: "system" },
        { title: "HDMI-CEC", detail: "Television controls", action: "cec" },
        { title: "Power", detail: "Restart or shut down", action: "power" }
    ]
    readonly property var sinks: Pipewire.nodes.values.filter(n => n.isSink && n.audio && !n.isStream)
    readonly property var audioTiles: [
        { title: "Quieter", detail: volume, action: "down" },
        { title: "Mute / unmute", detail: volume, action: "mute" },
        { title: "Louder", detail: volume, action: "up" },
        { title: "Next output", detail: Pipewire.defaultAudioSink?.description ?? "No audio output", action: "output", icon: "mute" },
        { title: "HDMI", detail: outputLabel("hdmi"), action: "hdmi", icon: "cec" },
        { title: "Bluetooth", detail: outputLabel("bluez"), action: "bluez", icon: "bluetooth" }
    ]
    function devices(kind) {
        return sinks.filter(n => (n.name + " " + n.description).toLowerCase().includes(kind))
    }
    function outputLabel(kind) {
        const options = devices(kind)
        return options.length ? options[0].description : "Not available"
    }
    readonly property var powerTiles: [
        { title: "Restart", detail: "Ask before restarting", action: "reboot" },
        { title: "Shut down", detail: "Ask before shutting down", action: "poweroff", icon: "power" },
        { title: "Back", detail: "Return to " + returnPage, action: "back" }
    ]
    readonly property bool browsing: page === "Videos" || page === "Music"
    readonly property bool compact: ["apps", "settings", "pick"].includes(page)
    readonly property int tileColumns: home || page === "apps" ? 4 : 3
    readonly property var tiles: ({
        home: homeTiles, apps: appTiles, settings: settingsTiles, audio: audioTiles,
        power: powerTiles, edit: shortcuts, pick: catalog
    })[page] ?? []
    property int slot: 0
    property string activeApp: ""
    property bool fullBrowser: false
    Process {
        id: browserKeys
        readonly property bool wanted: root.online && root.fullBrowser && !overlays.interactive
        // Reset stale compositor bindings after a dashboard reconnect.
        property var enabledKeys: null
        property bool requested: false
        // hyprctl can exit zero even for an eval error. The Lua backend
        // replies "ok" only after a successful evaluation.
        stdout: StdioCollector { id: browserReply }
        Component.onCompleted: Qt.callLater(apply)
        function apply() {
            if (running || enabledKeys === wanted) return
            requested = wanted
            command = ["hyprctl", "eval", "visusBrowserKeys(" + requested + ")"]
            running = true
        }
        onWantedChanged: {
            browserRetry.stop()
            browserRetry.interval = 200
            apply()
        }
        onExited: (code, status) => {
            // A failed command can leave either Chrome or an overlay without
            // arrows. Retry the current preference, never a stale request.
            if (code === 0 && status === 0 && browserReply.text.trim() === "ok") {
                enabledKeys = requested
                browserRetry.stop()
                browserRetry.interval = 200
                Qt.callLater(apply)
            } else {
                enabledKeys = null
                if (requested !== wanted) Qt.callLater(apply)
                else if (browserRetry.interval <= 3200) browserRetry.restart()
                else if (wanted) root.send("notification.show", {
                    text: "Chrome keys unavailable · Menu for field controls · Home to exit"
                })
            }
        }
    }
    Timer {
        id: browserRetry
        interval: 200
        onTriggered: {
            interval *= 2
            browserKeys.apply()
        }
    }
    property int spotifyPid: 0
    readonly property var music: spotifyPid ? Mpris.players.values.find(
        p => p.dbusName === "org.mpris.MediaPlayer2.chromium.instance" + spotifyPid) ?? null : null
    property bool nowPlaying: false
    readonly property bool canToggleMusic: !!music?.canTogglePlaying
    // Home and Now Playing share one clock. Do not poll under the saver.
    readonly property real trackDuration: music?.lengthSupported && music.positionSupported &&
        music.length > 0 && music.playbackState !== MprisPlaybackState.Stopped ? music.length : 0
    property real elapsed: 0
    function sampleMusic() {
        elapsed = trackDuration > 0 && music ? Math.max(0, Math.min(music.position, trackDuration)) : 0
    }
    onMusicChanged: {
        if (!music) nowPlaying = false
        sampleMusic()
    }
    onTrackDurationChanged: sampleMusic()
    Timer {
        running: root.home && !root.saving && !root.activeApp && !root.photo && !wireless.item &&
                 root.trackDuration > 0 && !!root.music?.isPlaying
        interval: 1000; repeat: true; triggeredOnStart: true
        onTriggered: root.sampleMusic()
    }
    Connections {
        target: root.music
        function onTrackChanged() { root.sampleMusic() }
        function onPositionChanged() { root.sampleMusic() }
        function onPlaybackStateChanged() { root.sampleMusic() }
    }
    onCanToggleMusicChanged: {
        if (!canToggleMusic && row === 4 && selected === 1) selected = 0
    }
    onSpotifyPidChanged: {
        // Never carry a focused playback command over to a different browser.
        nowPlaying = false
        if (row !== 4) return
        if (!spotifyPid) row = 1
        selected = spotifyPid || dock ? 0 : homeChoice
    }
    property bool saving: false
    // Session-local wake diagnostics only. No button identity, text or timestamps.
    property int saverExits: 0
    property int ipcConsumed: 0
    // A held receiver button can arrive as many separate Return presses.
    // Wait for a quiet interval, even when idle resume preceded the key.
    function wakeSaver() {
        if (!saving && !wakeGuard.running) return false
        if (saving) saverExits++
        wakeGuard.restart()
        saving = false
        return true
    }
    // Local compositor shortcut. No navigation, approval or text injection.
    IpcHandler {
        target: "screensaver"
        function status(): string {
            return JSON.stringify({
                saving: root.saving, visible: saverView.visible, dashboard: window.visible,
                guard: wakeGuard.running, exits: root.saverExits, ipcConsumed: root.ipcConsumed
            })
        }
        function wake(): bool {
            if (!root.wakeSaver()) return false
            root.ipcConsumed++
            return true
        }
    }
    property var photo: null
    readonly property bool canSave: home && !photo && !activeApp && !wireless.item && !pendingPower && !overlays.interactive
    onCanSaveChanged: if (!canSave && saving) wakeSaver()
    function musicAction(index) {
        if (!spotifyPid) return
        if (index === 0 && music) {
            row = 4
            selected = 0
            nowPlaying = true
        } else if (index === 0) send("app.launch", {id: "spotify"})
        else if (index === 2 || canToggleMusic)
            send("spotify.control", {pid: spotifyPid, command: index === 2 ? "stop" : "playpause"})
    }
    property bool online: false
    property bool remotePower: false

    FolderListModel {
        id: files
        folder: "file://" + Quickshell.env("HOME") + (root.page === "Music" ? "/Music" : "/Videos")
        showDirs: false
        caseSensitive: false
        nameFilters: root.page === "Music" ? ["*.mp3", "*.flac", "*.ogg", "*.m4a", "*.wav", "*.opus"]
                                           : ["*.mkv", "*.mp4", "*.webm", "*.mov", "*.avi", "*.m4v"]
    }

    function send(name, data = {}) {
        if (!online) { message = "Waiting for Visus Core"; return }
        const call = request.createObject(root, { command: ["visusctl", name, JSON.stringify(data)] })
        call.running = true
    }
    Component {
        id: request
        Process {
            onExited: (code, status) => {
                if ((code !== 0 || status !== 0) && !root.pendingPower) root.message = "Action unavailable"
                destroy()
            }
        }
    }
    function eventReceived(e) {
        if (e.event === "heartbeat") return
        if (e.event === "snapshot") {
            localKeyRequired = e.remoteEnabled !== false
            online = true
        }
        if (e.preferences) Appearance.apply(e.preferences)
        if (e.photo !== undefined) photo = e.photo
        if (e.shortcuts) pinned = e.shortcuts
        if (e.layers) overlays.sync(e.layers)
        if (e.event === "signin-ok") overlays.signInOK(e.id)
        if (e.fullBrowser !== undefined) fullBrowser = e.fullBrowser
        if (e.active !== undefined) activeApp = e.active
        if (e.spotifyPid !== undefined) spotifyPid = e.spotifyPid
        if (e.event === "spotify-login-prompt" && !activeApp && !spotifyPid) {
            wireless.source = ""
            navigate("home")
            wireless.setSource("AppSettings.qml", { localKeyRequired, spotifyLogin: true })
        }
        if (e.event === "smart-home" && !activeApp && !photo && !pendingPower && !wireless.item) {
            if (saving) wakeSaver()
            nowPlaying = false
            wireless.setSource("SmartHome.qml", { localKeyRequired })
        }
        if (e.event === "saver") {
            if (canSave) saving = true
            else message = "Start the screensaver from Home"
        }
        if (e.event === "volume") volume = e.percent + "%" + (e.muted ? " · muted" : "")
        if (e.event === "navigate" || e.event === "power") {
            if (wireless.item) wireless.source = ""
            content.forceActiveFocus()
            navigate(e.page ?? "power")
            if (e.event === "power") {
                selected = e.command === "poweroff" ? 1 : 0
                remotePower = true
                activate(e.command)
                powerTimeout.restart()
            }
        }
    }
    Process {
        id: stream
        command: ["visusctl", "watch"]
        running: true
        stdout: SplitParser {
            onRead: line => {
                try { root.eventReceived(JSON.parse(line)) }
                catch (err) { console.warn("Invalid Core event:", err.message) }
            }
        }
        onExited: {
            root.fullBrowser = false
            root.online = false
            root.photo = null
            root.activeApp = ""
            root.spotifyPid = 0
            overlays.sync(null)
            retry.restart()
        }
    }
    Timer { id: retry; interval: 1200; onTriggered: stream.running = true }
    Timer { id: powerTimeout; interval: 19000; onTriggered: { if (root.remotePower) root.back() } }
    Overlays {
        id: overlays
        promptActive: !!root.pendingPower || !!wireless.item?.promptActive || root.photo?.phase === "offered"
        volume: root.volume
        appName: root.activeApp === "mpv" ? "Local media" : root.catalog.find(a => a.action === root.activeApp)?.title ?? ""
        onAction: (name, data) => root.send(name, data)
    }
    NotificationServer {
        id: systemNotices
        onNotification: notice => {
            if (notice.summary && root.online)
                root.send("notification.show", { type: "system", text: notice.summary.slice(0, 150) })
        }
    }
    // Keep each timeout fixed. With Quickshell 0.3 a changed timeout
    // can receive Wayland idle events without notifying QML.
    Instantiator {
        model: [1, 3, 5, 10, 15]
        delegate: IdleMonitor {
            required property int modelData
            enabled: root.canSave && Appearance.saver === modelData
            timeout: modelData * 60
            onIsIdleChanged: {
                if (isIdle && enabled && root.canSave && !wakeGuard.running) root.saving = true
                else if (root.saving && !isIdle) root.wakeSaver()
            }
        }
    }
    Timer { id: wakeGuard; interval: 450 }
    IdleMonitor {
        enabled: Appearance.timeout > 0 && !root.activeApp
        timeout: Math.max(1, Appearance.timeout * 60)
        onIsIdleChanged: Quickshell.execDetached(["hyprctl", "dispatch",
            isIdle ? "hl.dsp.dpms({action='off'})" : "hl.dsp.dpms({action='on'})"])
    }
    function play(index) {
        if (index >= 0 && index < files.count)
            send("media.play", { folder: page, file: files.get(index, "fileName") })
    }
    function clearPower() {
        if (remotePower) send("power.cancel")
        remotePower = false
        pendingPower = ""
        powerTimeout.stop()
    }

    function navigate(destination) {
        if (home && row === 1 && !dock) homeChoice = selected
        preferredColumn = -1
        tabReturn = 0
        nowPlaying = false
        if (saving) wakeSaver()
        returnPage = row === 1 && (page === "apps" || page === "settings") ? page : "home"
        row = 1
        page = destination
        selected = destination === "settings" ? settingsChoice : 0
        clearPower()
        message = ""
    }
    function choose(line, index, action) {
        if (pendingPower !== "") {
            if (action === pendingPower) activate(action)
            return
        }
        preferredColumn = -1
        row = line
        selected = index
        activate(action)
    }
    function enter() {
        if (dock && row !== 4) chooseDock(dockIndex)
        else if (row === 0) activate(tabs[selected].action)
        else if (browsing) play(library.currentIndex)
        else if (row === 2) activate(quickActions[selected])
        else if (row === 3) activate("power")
        else if (row === 4) musicAction(selected)
        else activate(tiles[selected].action)
    }
    function showMedia() {
        navigate("apps")
        selected = appTiles.findIndex(item => item.action === "Videos")
    }
    function move(dx, dy) {
        if (pendingPower !== "") return
        if (dock && row !== 4) {
            if (dy < 0 && spotifyPid) { row = 4; selected = 0 }
            else if (dy > 0) showMedia()
            else dockIndex = Math.max(0, Math.min(dockEntries.length - 1, dockIndex + dx))
        } else if (row === 4) {
            if (dy) {
                if (dock && dy < 0) return
                row = dy > 0 ? 1 : 0
                selected = dy > 0 && !dock ? homeChoice : 0
            }
            else {
                selected = Math.max(0, Math.min(2, selected + dx))
                if (selected === 1 && !canToggleMusic) selected += dx
            }
        } else if (row === 0) {
            if (dy > 0) {
                row = 1
                selected = home ? Math.max(0, Math.min(3, selected - 1)) : tabReturn
            } else selected = Math.max(0, Math.min(tabs.length - 1, selected + dx))
        } else if (browsing) {
            if (dy < 0 && library.currentIndex <= 0) {
                row = 0
                selected = page === "Videos" ? 1 : 2
            } else if (library.count) {
                const step = dx ? dx * library.pageSize : dy
                library.currentIndex = Math.max(0, Math.min(library.count - 1, library.currentIndex + step))
                // A held arrow can outrun ListView's animated scrolling.
                library.positionViewAtIndex(library.currentIndex, ListView.Contain)
            }
        } else if (row === 1) {
            const columns = tileColumns
            if (dy < 0 && home && spotifyPid) {
                homeChoice = selected
                row = 4
                selected = 0
            } else if (dy < 0 && selected < columns) {
                tabReturn = selected
                row = 0
                selected = home ? selected + 1 : page === "apps" ? 3 : 4
            } else if (home && dy > 0) {
                row = 2
                selected = [0, 2, 4, shortcuts.length][selected]
            } else {
                const start = selected - selected % columns
                if (dx) {
                    const next = selected + dx
                    if (next >= start && next < Math.min(start + columns, tiles.length)) {
                        selected = next
                        preferredColumn = -1
                    }
                } else if (start + dy * columns < tiles.length) {
                    if (preferredColumn < 0) preferredColumn = selected % columns
                    selected = Math.min(start + dy * columns + preferredColumn, tiles.length - 1)
                    // Keep the existing video → screen shortcut on the short last row.
                    if (page === "apps" && dy > 0 && tiles[start + 3]?.action === "video" && preferredColumn === 3)
                        selected = appTiles.findIndex(item => item.action === "screen")
                }
            }
        } else if (row === 2) {
            if (dy > 0) { row = 3; selected = 0 }
            else if (dy < 0) { row = 1; selected = Math.min(3, Math.floor(selected / 2)) }
            else selected = Math.max(0, Math.min(quickActions.length - 1, selected + dx))
        } else if (dy < 0) { row = 2; selected = shortcuts.length + 1 }
    }
    function back() {
        if (pendingPower !== "") {
            clearPower()
            message = "Power action cancelled"
            return
        }
        const from = page
        // Remember the category, never an action inside it or the power tile.
        if (from === "settings" && row === 1)
            settingsChoice = settingsTiles[selected]?.action === "power" ? 0 : selected
        const destination = from === "pick" ? "edit" : from === "edit" ? "apps" :
            from === "audio" ? "settings" : browsing || from === "power" ? returnPage : "home"
        navigate(destination)
        if (destination === "edit") selected = slot
        else if (destination === "home" && !dock) {
            if (from === "power") row = 3
            else selected = homeChoice
        } else if (destination === "apps" || destination === "settings") {
            selected = Math.max(0, tiles.findIndex(item => item.action === from))
        }
    }
    function run(command, description) {
        if (actionProcess.running) {
            message = "Please wait for the previous action"
            return
        }
        actionProcess.description = description
        // The shell reports a missing executable with exit code 127.
        actionProcess.command = ["/bin/sh", "-c", "exec \"$@\"", "dashboard"].concat(command)
        message = "Starting " + description + "…"
        actionProcess.running = true
    }
    function activate(action, localKey = false) {
        if (pendingPower !== "") {
            if ((remotePower || localKeyRequired) && !localKey) return
            let requested = pendingPower
            clearPower()
            run(["systemctl", requested], requested === "reboot" ? "Restart" : "Shut down")
            return
        }
        if (page === "edit" && row === 1) {
            slot = selected
            navigate("pick")
            return
        }
        if (page === "pick" && row === 1) {
            const ids = pinned.slice()
            const other = ids.indexOf(action)
            if (other >= 0) ids[other] = ids[slot]
            ids[slot] = action
            send("shortcuts.set", {ids})
            navigate("edit")
            selected = slot
            return
        }
        switch (action) {
        case "display": case "network": case "system":
            wireless.setSource("SystemSettings.qml", { category: action })
            break
        case "bluetooth": wireless.setSource("Wireless.qml", {wifi: false}); break
        case "smart": wireless.setSource("SmartHome.qml", { localKeyRequired }); break
        case "clients": wireless.setSource("AppSettings.qml", { localKeyRequired }); break
        case "remote": wireless.setSource("Remote.qml"); break
        case "assistant": wireless.setSource("AskAI.qml"); break
        case "photo": case "video": case "screen":
            if (action !== "photo" && spotifyPid) message = "Stop Spotify before sharing"
            else if (localKeyRequired) send(action + ".open")
            else message = "Set up the phone remote first"
            break
        case "cec": wireless.setSource("Cec.qml"); break
        case "home": case "apps": case "Videos": case "Music": case "edit":
        case "settings": case "audio": case "power": navigate(action); break
        case "back": back(); break
        case "down": case "up": case "mute":
            send("volume.control", {command: action})
            break
        case "output": case "hdmi": case "bluez": {
            const options = action === "output" ? sinks : devices(action)
            if (!options.length) { message = "No matching audio output available"; break }
            const next = options[(options.indexOf(Pipewire.defaultAudioSink) + 1) % options.length]
            Pipewire.preferredDefaultAudioSink = next
            message = "Requested output: " + next.description
            break
        }
        case "reboot": case "poweroff":
            pendingPower = action
            message = (remotePower ? "Phone: " : "") + (action === "reboot" ? "Restart" : "Shut down") +
                "? " + (remotePower || localKeyRequired ? "Local F12" : "Enter") + " to confirm · Back to cancel"
            break
        default:
            if (catalog.some(app => app.action === action)) send("app.launch", {id: action})
        }
    }
    function refresh() {
        if (!networkProcess.running) networkProcess.running = true
        if (!volumeProcess.running) volumeProcess.running = true
    }

    property string lastNetwork: ""
    onNetworkChanged: {
        if (online && lastNetwork && network !== lastNetwork)
            send("notification.show", {type: "network", text: "Network: " + network})
        lastNetwork = network
    }
    onMessageChanged: toast.restart()
    Timer { id: toast; interval: 3500; onTriggered: { if (!root.pendingPower) root.message = "" } }
    Timer { interval: 1000; running: true; repeat: true; onTriggered: root.now = new Date() }
    Timer { interval: 5000; running: true; repeat: true; triggeredOnStart: true; onTriggered: root.refresh() }
    Process {
        id: networkProcess
        command: ["/bin/sh", "-c", "LC_ALL=C exec nmcli -t -f STATE general"]
        stdout: StdioCollector { onStreamFinished: root.network = this.text.trim() || "Unknown" }
        onExited: (code, status) => { if (code !== 0 || status !== 0) root.network = "Unavailable" }
    }
    Process {
        id: volumeProcess
        command: ["/bin/sh", "-c", "LC_ALL=C exec wpctl get-volume @DEFAULT_AUDIO_SINK@"]
        stdout: StdioCollector {
            onStreamFinished: {
                let match = this.text.match(/Volume:\s*([0-9.]+)/)
                root.volume = match ? Math.round(Number(match[1]) * 100) + "%" + (this.text.indexOf("[MUTED]") >= 0 ? " · muted" : "") : "Unknown"
            }
        }
        onExited: (code, status) => { if (code !== 0 || status !== 0) root.volume = "Unavailable" }
    }
    Process {
        id: actionProcess
        property string description: ""
        onExited: (code, status) => {
            if (!root.pendingPower)
                root.message = description + (code === 0 && status === 0 ? " completed" : " failed or is unavailable")
            root.refresh()
        }
    }

    // Home must cover a parked player without joining its tiling layout.
    PanelWindow {
        id: window
        visible: !root.activeApp
        anchors { left: true; top: true; right: true; bottom: true }
        exclusionMode: ExclusionMode.Ignore
        WlrLayershell.namespace: "visus-home"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: overlays.interactive ? WlrKeyboardFocus.None : WlrKeyboardFocus.Exclusive
        color: Appearance.night

        Item {
            id: content
            width: 1920; height: 1080
            anchors.centerIn: parent
            scale: Math.min(window.width / width, window.height / height)
            focus: true
            Keys.onPressed: event => {
                if (root.wakeSaver()) {
                    event.accepted = true
                    return
                }
                if (wireless.item) return
                if (root.nowPlaying && !root.photo) {
                    switch (event.key) {
                    case Qt.Key_Left: playerView.move(-1); break
                    case Qt.Key_Right: playerView.move(1); break
                    case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Select:
                        if (!event.isAutoRepeat) playerView.activate(playerView.choice)
                        break
                    case Qt.Key_Home: case Qt.Key_Back: case Qt.Key_Backspace: case Qt.Key_Escape:
                        root.nowPlaying = false
                        break
                    }
                    event.accepted = true
                    return
                }
                if (root.photo) {
                    if (!event.isAutoRepeat) {
                        if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select, Qt.Key_F12].includes(event.key))
                            photoViewer.confirm(event.key === Qt.Key_F12)
                        else if ([Qt.Key_Back, Qt.Key_Backspace, Qt.Key_Escape, Qt.Key_Home].includes(event.key))
                            photoViewer.decline()
                    }
                    event.accepted = true
                    return
                }
                switch (event.key) {
                case Qt.Key_Home: root.send("app.home"); break
                case Qt.Key_F12:
                    if (root.pendingPower && !event.isAutoRepeat) root.activate(root.pendingPower, true)
                    break
                case Qt.Key_Escape: case Qt.Key_Back: case Qt.Key_Backspace: root.back(); break
                case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Select:
                    if (!event.isAutoRepeat) root.enter()
                    break
                case Qt.Key_Left: root.move(-1, 0); break
                case Qt.Key_Right: root.move(1, 0); break
                case Qt.Key_Up: root.move(0, -1); break
                case Qt.Key_Down: root.move(0, 1); break
                default: return
                }
                event.accepted = true
            }

            component Label: Text {
                color: "#f6f9ff"
                font.pixelSize: Appearance.px(28)
                textFormat: Text.PlainText
                elide: Text.ElideRight
            }
            Current {
                width: parent.width; height: root.dock ? 1000 : 680
                visible: Appearance.wallpaper === "aurora" && !root.saving && !root.nowPlaying &&
                         !wireless.item && !root.photo && !root.activeApp
                step: root.dock ? root.dockIndex : root.selected
                drift: root.home
                opacity: root.home ? 1 : .34
                Behavior on opacity { enabled: Appearance.animations; NumberAnimation { duration: 280 } }
            }
            Rectangle {
                width: parent.width; height: root.dock ? 1000 : 680
                gradient: Gradient {
                    GradientStop { position: 0; color: Appearance.night }
                    GradientStop { position: .26; color: "#0008090d" }
                    GradientStop { position: .72; color: "#0008090d" }
                    GradientStop { position: 1; color: Appearance.night }
                }
            }
            Rectangle {
                width: 1050; height: root.dock ? 1000 : 680
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: .45; color: Appearance.night }
                    GradientStop { position: 1; color: "#0008090d" }
                }
            }
            Row {
                x: 92; y: 58; spacing: 18
                Item {
                    width: 52; height: 42
                    Repeater {
                        model: 2
                        Rectangle {
                            required property int index
                            x: index ? 30 : 10; width: 13; height: 46; radius: 3
                            rotation: index ? 30 : -30
                            color: index ? Appearance.accent : "#f4f8ff"
                        }
                    }
                }
                Label { text: "VISUS"; font.pixelSize: Appearance.px(36); font.weight: Font.Bold; font.letterSpacing: 6 }
            }
            Row {
                visible: !root.dock
                anchors.horizontalCenter: parent.horizontalCenter
                y: 40; spacing: 12
                Repeater {
                    model: root.tabs
                    Rectangle {
                        required property var modelData
                        required property int index
                        readonly property bool chosen: root.row === 0 && root.selected === index
                        readonly property bool here: root.page === modelData.action
                        width: tabText.implicitWidth + 48; height: 72; radius: 36
                        color: chosen ? Appearance.accent : "transparent"
                        Label {
                            id: tabText
                            anchors.centerIn: parent
                            text: modelData.title; font.pixelSize: Appearance.px(30)
                            font.weight: Font.DemiBold
                            color: chosen ? "#081521" : here ? "white" : "#c0ccda"
                        }
                        Rectangle {
                            visible: here && !chosen
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: 67; width: 34; height: 4; radius: 2; color: Appearance.accent
                        }
                        MouseArea { anchors.fill: parent; onClicked: root.choose(0, index, modelData.action) }
                    }
                }
            }
            Row {
                visible: !root.dock
                anchors.right: parent.right; anchors.rightMargin: 92; y: 59; spacing: 25
                Glyph { name: "network"; width: 38; tint: root.connected ? "#e5f4ff" : "#ffbc76" }
                Label {
                    text: Qt.formatTime(root.now, "HH:mm")
                    font.pixelSize: Appearance.px(30); font.weight: Font.Medium
                }
            }
            Column {
                id: heading
                visible: !root.dock
                x: 94; y: root.home ? 226 : 184
                spacing: 12
                readonly property var choice: root.row === 2 ? root.shortcuts[root.selected] :
                    root.row === 1 ? root.homeTiles[root.selected] : null
                Label {
                    text: root.home ? Qt.formatDate(root.now, "dddd, d MMMM") : root.browsing ? "Local library" :
                          root.page === "apps" ? "Streaming & local media" : root.page === "edit" ? "Choose a shortcut to replace" :
                          root.page === "pick" ? "Select an app for slot " + (root.slot + 1) : "System"
                    font.pixelSize: Appearance.px(24); font.weight: Font.DemiBold
                    font.capitalization: Font.AllUppercase; font.letterSpacing: 3; color: Appearance.accent
                }
                Label {
                    x: -4
                    text: root.home ? root.greeting : root.browsing ? root.page :
                        ({settings:"Settings",power:"Power",audio:"Audio",edit:"Quick launch",pick:"Choose app"})[root.page] ?? "Apps"
                    font.pixelSize: Appearance.px(root.home ? 92 : 72)
                    font.weight: Font.DemiBold; font.letterSpacing: -3
                }
                Label {
                    visible: root.home
                    text: root.row === 4 ? "Spotify" : root.row === 3 ? "Power" :
                          root.row === 0 ? root.tabs[root.selected]?.title ?? "" :
                          heading.choice?.detail ?? root.volume
                    font.pixelSize: Appearance.px(32); color: Appearance.muted
                    onTextChanged: if (visible && Appearance.animations) reveal.restart()
                    transform: Translate { id: offset }
                    NumberAnimation { id: reveal; target: offset; property: "x"; from: 18; to: 0; duration: 220; easing.type: Easing.OutCubic }
                }
            }
            HomeDock {
                anchors.fill: parent; visible: root.dock
                now: root.now; entries: root.dockEntries
                current: root.row === 4 ? -1 : root.dockIndex
                connected: root.connected; muted: root.muted
                onChoose: index => root.chooseDock(index)
                onMediaRequested: root.showMedia()
            }
            SpotifyWidget {
                x: 1228; y: 170
                visible: root.home && root.spotifyPid !== 0
                selected: root.row === 4 ? root.selected : -1
                player: root.music
                progress: root.trackDuration > 0 ? root.elapsed / root.trackDuration : -1
                onChoose: index => root.musicAction(index)
            }
            HomeRow {
                visible: root.home && !root.dock
                x: 88; y: 565; width: 1744; height: 452
                tiles: root.homeTiles; shortcuts: root.shortcuts
                row: root.row; selected: root.selected
                volume: root.volume; muted: root.muted; volumeKeys: root.volumeKeys
                onChosen: (line, index, action) => root.choose(line, index, action)
            }

            Grid {
                x: 88; y: 355
                readonly property bool fourRows: root.tiles.length > 3 * columns
                transform: Translate { id: lift }
                onVisibleChanged: if (visible && Appearance.animations) arrive.restart()
                NumberAnimation { id: arrive; target: lift; property: "y"; from: 42; to: 0; duration: 310; easing.type: Easing.OutQuart }
                visible: !root.browsing && !root.home
                columns: root.tileColumns
                spacing: root.compact ? 18 : 24
                Repeater {
                    model: root.tiles
                    Panel {
                        required property var modelData
                        required property int index
                        width: (1744 - (root.tileColumns - 1) * parent.spacing) / root.tileColumns
                        height: parent.fourRows ? 148 : root.compact ? 182 : 190
                        readonly property bool launcher: ["apps", "edit", "pick"].includes(root.page)
                        surface: launcher ? "#ee1b1d26" : "#00162334"
                        base: launcher ? "#f2111219" : "#00101926"
                        border.color: highlighted ? Appearance.accent : launcher ? "#18ffffff" : "transparent"
                        Rectangle {
                            visible: !parent.launcher && !parent.highlighted
                            x: 24; width: parent.width - 48; height: 1
                            anchors.bottom: parent.bottom; color: "#35cdeaff"
                        }
                        highlighted: root.row === 1 && root.selected === index
                        AppIcon {
                            x: launcher ? (parent.width - width) / 2 : 72 - width / 2
                            y: launcher ? (parent.height < 160 ? 39 : 56) - width / 2 : (parent.height - height) / 2
                            width: branded && parent.height >= 160 ? 72 : 52
                            name: modelData.icon ?? modelData.action
                            tint: highlighted ? "white" : modelData.accent ?? Appearance.accent
                        }
                        Column {
                            x: launcher ? 18 : 138; width: parent.width - x - 18
                            y: launcher ? (parent.height < 160 ? 70 : 100) : (parent.height - height) / 2
                            spacing: 3
                            Label { horizontalAlignment: launcher ? Text.AlignHCenter : Text.AlignLeft; width: parent.width; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 24; text: modelData.title; font.pixelSize: Appearance.px(launcher ? 29 : 33); font.weight: Font.DemiBold }
                            Label { horizontalAlignment: launcher ? Text.AlignHCenter : Text.AlignLeft; width: parent.width; text: modelData.detail; font.pixelSize: Appearance.px(23); color: Appearance.muted }
                        }
                        MouseArea { anchors.fill: parent; onClicked: root.choose(1, index, modelData.action) }
                    }
                }
            }

            Label {
                visible: root.browsing && library.count > 0
                anchors.right: library.right; anchors.bottom: library.top; anchors.bottomMargin: 24
                color: Appearance.muted
                text: (library.count > library.pageSize ? "← →  Page     ·     " : "") +
                      (library.currentIndex + 1) + " / " + library.count
            }
            // The local library uses the same focus treatment as the app grid.
            ListView {
                id: library
                visible: root.browsing
                x: 88; y: 410; width: 1744; height: 538; spacing: 12; clip: true
                // Attach on entry so the first file gets focus even if
                // the folder was empty when the dashboard started.
                model: root.browsing ? files : null
                readonly property int pageSize: 5
                // A folder can also receive its first file while already open.
                onCountChanged: if (count && currentIndex < 0) currentIndex = 0
                delegate: Panel {
                    required property string fileName
                    required property int index
                    width: library.width; height: 98; radius: 20
                    highlighted: root.row === 1 && ListView.isCurrentItem
                    scale: 1
                    Glyph { x: 32; anchors.verticalCenter: parent.verticalCenter; width: 42; name: root.page }
                    Label { x: 100; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 132; text: fileName; font.pixelSize: Appearance.px(33); elide: Text.ElideMiddle }
                    MouseArea { anchors.fill: parent; onClicked: root.play(index) }
                }
                Label {
                    visible: !files.count
                    text: "No supported files in /home/tv/" + root.page
                    color: "#d2ddeb"; font.pixelSize: Appearance.px(34)
                }
            }

            Label {
                // In Apps the last row starts with Quick launch.
                x: root.page === "apps" ? 560 : 94
                y: root.dock ? 691 : root.page === "apps" ? 910 : 969
                width: Math.min(1400, parent.width - x - 88)
                text: root.message; color: root.pendingPower ? "#ffcc7b" : "#c2eaff"
            }
            NowPlaying {
                id: playerView
                anchors.fill: parent; z: 8
                visible: root.nowPlaying
                player: root.music
                duration: root.trackDuration
                elapsed: root.elapsed
                onDismissed: root.nowPlaying = false
                onAction: command => {
                    if (command === "open") root.send("app.launch", {id: "spotify"})
                    else root.send("spotify.control", {pid: root.spotifyPid, command})
                }
            }
            PhotoViewer {
                id: photoViewer
                anchors.fill: parent; z: 12
                stateData: root.photo
                focused: root.online && content.activeFocus && !root.activeApp && !wireless.item &&
                         !root.pendingPower && !overlays.interactive && !root.saving
                onAcceptOffer: identifier => root.send("photo.approve", {id:identifier})
                onDismiss: root.send("photo.close", {id:root.photo.id})
            }
            // Track motion on the permanent canvas. A newly visible saver
            // MouseArea gets an initial hover even for a stationary cursor.
            // Waking inside that visibility binding can leave the clock stuck.
            HoverHandler {
                readonly property point location: point.position
                onLocationChanged: if (root.saving) Qt.callLater(root.wakeSaver)
            }
            // Idle resume or pointer motion can hide the clock before the
            // actual click arrives. Shield the focused controls during wake.
            MouseArea {
                anchors.fill: parent; z: 11
                visible: wakeGuard.running && root.canSave
                acceptedButtons: Qt.AllButtons
                onPressed: root.wakeSaver()
                onWheel: wheel => { wheel.accepted = true }
            }
            AuroraSaver {
                id: saverView
                anchors.fill: parent; visible: root.saving; z: 10
                now: root.now; player: Appearance.saverMusic ? root.music : null
                onWake: root.wakeSaver()
            }
            Loader {
                id: wireless
                anchors.fill: parent
                onLoaded: item.forceActiveFocus()
                onStatusChanged: if (status === Loader.Error) root.message = "Cannot open this section"
                Connections {
                    target: wireless.item
                    ignoreUnknownSignals: true
                    function onOpenWifi() { wireless.setSource("Wireless.qml", {wifi:true}) }
                    function onPreferencesChangedByUser(values) { Appearance.apply(values) }
                    function onClosed(goHome) {
                        if (wireless.item && wireless.source.toString().endsWith("Remote.qml")) root.send("remote.cancel")
                        wireless.source = ""
                        content.forceActiveFocus()
                        if (goHome) root.navigate("home")
                    }
                }
            }
        }
    }
}
