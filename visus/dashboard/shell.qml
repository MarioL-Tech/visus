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
    // Loaded setup panels capture the policy at entry. Tighten it on
    // reconnect, but never relax an approval already shown to the user.
    onLocalKeyRequiredChanged: {
        if (localKeyRequired && wireless.item?.localKeyRequired === false)
            wireless.item.localKeyRequired = true
    }
    property string filmOffer: ""
    property var filmRequest: null
    onFilmOfferChanged: filmRequest = null
    function filmEnded() {
        if (filmRequest && wireless.item?.sessionEnded) wireless.item.sessionEnded()
    }
    function withdrawFilm() {
        const id = filmRequest?.id
        if (!id) return
        filmOffer = ""
        if (online) send("assistant.withdraw", {id})
    }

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
    readonly property var homeTiles: [
        { title: "Watch", action: "Videos" },
        { title: "Listen", action: "Music" },
        { title: "Apps", action: "apps" },
        { title: "Settings", action: "settings" }
    ]
    readonly property var tabs: [{ title: "Home", action: "home" }].concat(homeTiles, [{title:"Smart Home", action:"smart"}])
    readonly property var catalog: [
        { title: "Jellyfin", accent: "#c594ff", action: "jellyfin" },
        { title: "YouTube", accent: "#ff616b", action: "youtube" },
        { title: "Netflix", accent: "#ff4767", action: "netflix" },
        { title: "Prime Video", accent: "#42bfff", action: "prime" },
        { title: "Disney+", accent: "#689aff", action: "disney" },
        { title: "Spotify", accent: "#45e99a", action: "spotify" },
        { title: "Joyn", accent: "#92deff", action: "joyn" },
        { title: "Chrome Browser", accent: "#79d7ff", action: "browser" },
        { title: "Videos", icon: "film", accent: "#67cbff", action: "Videos" },
        { title: "Music", icon: "note", accent: "#c59bff", action: "Music" }
    ]
    property var pinned: catalog.slice(0, 6).map(app => app.action)
    readonly property var shortcuts: pinned.map(id => catalog.find(app => app.action === id))
    readonly property var volumeKeys: ["down", "mute", "up"]
    readonly property var quickActions: shortcuts.map(s => s.action).concat(volumeKeys)
    // Keep the shared catalog, Home pins and shortcut editor official.
    readonly property var appTiles: catalog.map(app => app.action === "youtube"
        ? Object.assign({}, app, {detail: youtubeChoice.tileDetail}) : app).concat([
        {title:"Receive photo", action:"photo", icon:"remote"},
        {title:"Receive video", action:"video", icon:"film"},
        {title:"Quick launch", action:"edit", icon:"settings"},
        {title:"Receive screen", action:"screen", icon:"remote"},
        {title:"Ask AI", detail:"Offline film picks", action:"assistant", icon:"spark", accent:"#b7acff"}
    ])
    readonly property var settingsTiles: [
        { title: "Display", action: "display" },
        { title: "Audio", detail: volume, action: "audio", icon: "mute" },
        { title: "Network", action: "network" },
        { title: "Bluetooth", action: "bluetooth" },
        { title: "Applications", action: "clients", icon: "apps" },
        { title: "Phone remote", action: "remote" },
        { title: "System", action: "system" },
        { title: "HDMI-CEC", action: "cec" },
        { title: "Power", action: "power" }
    ]
    // Classify with the same audio candidates as before, but check names
    // against every sink, not just the current category or ready devices.
    readonly property var sinkNodes: Pipewire.nodes.values.filter(n => n.isSink)
    readonly property var sinks: sinkNodes.filter(n => n.audio && !n.isStream)
    property var outputVisit: []
    property var ambiguousOutputs: []
    property var outputRequest: null
    property string outputKind: ""
    property var outputRows: []
    property int outputIndex: -1
    property int outputTop: 0
    readonly property bool reviewingOutputs: outputKind !== ""
    readonly property bool audioFocused: page === "audio" && online && !activeApp && !photo &&
        !overlays.interactive && !wireless.item && content.activeFocus && content.Window.active
    onAudioFocusedChanged: if (!audioFocused) closeOutputs()
    onSinksChanged: syncOutputs()

    function uniqueOutput(node) {
        return !!node?.name?.trim() && sinkNodes.filter(n => n.name === node.name).length === 1
    }
    function outputText(value, node) {
        const text = value?.replace(/\s+/g, " ").trim()
        return text && text !== node.name ? text : ""
    }
    function syncOutputs() {
        if (page !== "audio") return
        // Never reuse a letter or revive a retired row, even if the same
        // object returns. A name collision also outlives a chooser reopen.
        const seen = outputVisit.map(e => e?.node && sinks.includes(e.node) ? e : null)
        const blocked = ambiguousOutputs.slice()
        for (const node of sinks) {
            const known = seen.some(e => e?.node === node)
            if (!known && seen.length >= 702) continue
            if (!uniqueOutput(node) && !blocked.includes(node)) blocked.push(node)
            if (known) continue
            const i = seen.length
            const tag = (i < 26 ? "" : String.fromCharCode(64 + Math.floor(i / 26))) +
                        String.fromCharCode(65 + i % 26)  // A through ZZ
            const title = outputText(node.description, node) || "Unnamed output"
            seen.push({node, tag, title, label: tag + "   ·   " + title})
        }
        ambiguousOutputs = blocked
        outputVisit = seen
    }
    function outputName(node) {
        return outputVisit.find(e => e?.node === node)?.label ||
            outputText(node.description, node) || "Unnamed output"
    }
    function devices(kind) {
        if (kind === "output") return sinks
        return sinks.filter(n => (n.name + " " + n.description).toLowerCase().includes(kind))
    }
    function outputProblem(entry) {
        if (!entry?.node || !outputVisit.includes(entry) || !sinks.includes(entry.node)) return "Unavailable"
        return !uniqueOutput(entry.node) || ambiguousOutputs.includes(entry.node) ? "Ambiguous" : ""
    }
    function outputLabel(kind) {
        const options = devices(kind)
        if (options.length > 1) return options.length + " listed"
        return options.length ? outputName(options[0]) : "Not available"
    }
    readonly property var audioTiles: [
        { title: "Quieter", action: "down" },
        { title: muted ? "Unmute" : "Mute", action: "mute" },
        { title: "Louder", action: "up" },
        { title: "Outputs", detail: outputLabel("output"), action: "output", icon: "mute" },
        { title: "HDMI", detail: outputLabel("hdmi"), action: "hdmi", icon: "cec" },
        { title: "Bluetooth", detail: outputLabel("bluez"), action: "bluez", icon: "bluetooth" }
    ]
    function openOutputs(kind) {
        if (!audioFocused || reviewingOutputs) return
        message = ""
        const options = devices(kind)
        const rows = outputVisit.filter(e => e && options.includes(e.node))
        if (!options.length) {
            const label = kind === "hdmi" ? "HDMI" : kind === "bluez" ? "Bluetooth" : "Outputs"
            if (outputRequest && !outputRequest.missing) message = "No match · " + label
            else outputRequest = {label, missing: true}
        } else if (rows.length !== options.length) {
            message = "Output list changed · Leave Audio and return"
        } else if (rows.length === 1) {
            requestOutput(rows[0], kind)
        } else {
            // Freeze exact rows, including disabled ones. Never collapse
            // this review to a single direct request as devices disappear.
            outputRows = rows
            outputKind = kind
        }
    }
    function closeOutputs() {
        outputKind = ""
        outputIndex = -1
        outputTop = 0
        outputRows = []
    }
    function requestOutput(entry, kind) {
        if (!audioFocused || outputProblem(entry) || !devices(kind).includes(entry.node)) {
            if (!reviewingOutputs) message = "Cannot distinguish this output · No request"
            return
        }
        closeOutputs()
        outputRequest = entry
        Pipewire.preferredDefaultAudioSink = entry.node
    }
    function moveOutput(step) {
        outputIndex = Math.max(-1, Math.min(outputRows.length - 1, outputIndex + step))
        outputTop = Math.max(0, Math.min(outputTop, outputIndex), outputIndex - 2)
    }
    function outputKey(event) {
        if (event.key === Qt.Key_Up) moveOutput(-1)
        else if (event.key === Qt.Key_Down) moveOutput(1)
        else if (!event.isAutoRepeat) {
            switch (event.key) {
            case Qt.Key_Home: closeOutputs(); send("app.home"); break
            case Qt.Key_Escape: case Qt.Key_Backspace: case Qt.Key_Back: closeOutputs(); break
            case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Select:
                if (outputIndex < 0) closeOutputs()
                else requestOutput(outputRows[outputIndex], outputKind)
                break
            }
        }
        event.accepted = true
    }
    function outputHint(entry) {
        const problem = outputProblem(entry)
        if (problem === "Unavailable") return "No longer listed · Back to refresh"
        if (problem) return "Device name missing or shared · No request this visit"
        const peers = outputRows.filter(e => e !== entry)
        const nick = outputText(entry.node.nickname, entry.node)
        if (nick && nick !== entry.title && !peers.some(e => e.node && outputText(e.node.nickname, e.node) === nick))
            return nick
        const title = entry.title
        if (peers.some(e => e.title === title)) return "Same name · physical connection unknown"
        if (title.length < 45) return ""
        // Show the distinguishing part even when the middle is elided.
        let at = 0
        for (const peer of peers) {
            let i = 0
            while (i < title.length && title[i] === peer.title[i]) ++i
            at = Math.max(at, i)
        }
        return "Name detail: " + (at > 12 ? "…" : "") + title.slice(Math.max(0, at - 12), at + 22) +
            (at + 22 < title.length ? "…" : "")
    }
    readonly property var powerTiles: [
        { title: "Restart", action: "reboot" },
        { title: "Shut down", action: "poweroff", icon: "power" },
        { title: "Back", action: "back" }
    ]
    readonly property bool browsing: page === "Videos" || page === "Music"
    property var pendingMedia: null
    readonly property string widgetFailure: "Spotify control unavailable · Check playback before trying again"
    readonly property string playUnconfirmed: "Play unconfirmed"
    readonly property string pauseUnconfirmed: "Pause unconfirmed"
    readonly property string toggleHint: message === playUnconfirmed || message === pauseUnconfirmed
        ? message + (nowPlaying ? " · Choose Open Spotify to check" : " · Check via the track title → Open Spotify")
        : ""
    property var launchRequest: null
    readonly property string missingApp: "App not installed. Check Settings → Applications."
    readonly property bool compact: ["apps", "settings", "pick"].includes(page)
    readonly property int tileColumns: home || page === "apps" ? 4 : 3
    readonly property var tiles: ({
        home: homeTiles, apps: appTiles, settings: settingsTiles, audio: audioTiles,
        power: powerTiles, edit: shortcuts, pick: catalog
    })[page] ?? []
    property int slot: 0
    // The picker shows a slot number, not subsequent changes to its pin.
    // Keep the entire reviewed order: a swap also replaces a second slot.
    property var pinReview: null
    property bool pinsKnown: false
    property var pinWrite: null
    function samePins(a, b) {
        return a.length === 6 && b.length === 6 && a.every((id, i) => id === b[i])
    }
    readonly property string pinHint: {
        if (page !== "edit") return ""
        if (pinWrite?.uncertain) return pinWrite.settled
            ? "Editing paused · Waiting for matching shortcuts · Back to leave"
            : "Editing paused · No client result yet · Back to leave"
        if (pinWrite) return "Saving shortcuts… · Back to leave"
        if (!pinsKnown) return "Waiting for shortcuts · Back to leave"
        return ""
    }
    // Saving replaces all six IDs. A client exit and a watch update can
    // arrive in either order. Never let a timer stand in for either one.
    // A match shows current pins, not who wrote them. If evidence never
    // arrives, editing stays paused. A separate refresh needs Core review:
    // restarting or adding a watch would also affect Ask sessions.
    Component {
        id: pinClient
        Process {
            id: save
            required property var ids
            property bool settled: false
            property bool matched: false
            property bool uncertain: false
            property Timer reminder: Timer {
                interval: 5000; running: true
                onTriggered: if (root.pinWrite === save) save.uncertain = true
            }
            command: ["visusctl", "shortcuts.set", JSON.stringify({ids})]
            function check() {
                if (root.pinWrite !== save || !settled || !matched) return
                root.pinWrite = null
                destroy()
            }
            onExited: (code, status) => {
                if (root.pinWrite !== save || settled) return
                settled = true
                if (code !== 0 || status !== 0) uncertain = true
                check()
            }
        }
    }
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
    onNowPlayingChanged: if (pendingMedia?.widgetCommand) withdrawMedia()
    readonly property bool canToggleMusic: !!music?.canTogglePlaying
    // Home and Now Playing share one clock. Do not poll under the saver.
    readonly property real trackDuration: music?.lengthSupported && music.positionSupported &&
        music.length > 0 && music.playbackState !== MprisPlaybackState.Stopped ? music.length : 0
    property real elapsed: 0
    function sampleMusic() {
        elapsed = trackDuration > 0 && music ? Math.max(0, Math.min(music.position, trackDuration)) : 0
    }
    onMusicChanged: {
        if (toggleHint) message = ""
        if (pendingMedia?.widgetCommand) withdrawMedia()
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
        function onPlaybackStateChanged() {
            // A pending Pause becomes Play if another controller pauses first.
            if (root.pendingMedia?.widgetCommand === "playpause") root.withdrawMedia()
            root.sampleMusic()
        }
    }
    onCanToggleMusicChanged: {
        if (!canToggleMusic && pendingMedia?.widgetCommand === "playpause") withdrawMedia()
        if (!canToggleMusic && row === 4 && selected === 1) selected = 0
    }
    onSpotifyPidChanged: {
        if (toggleHint) message = ""
        if (pendingMedia?.widgetCommand) withdrawMedia()
        // Never carry a focused playback command over to a different browser.
        nowPlaying = false
        if (row !== 4) return
        if (!spotifyPid) row = 1
        selected = spotifyPid || dock ? 0 : homeChoice
    }
    property bool saving: false
    onSavingChanged: if (saving) withdrawMedia()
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
    onPhotoChanged: if (photo) withdrawMedia()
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
        onStatusChanged: if (status === FolderListModel.Ready) Qt.callLater(library.restoreFile)
    }

    function withdrawMedia() {
        if (toggleHint) message = ""
        if (!pendingMedia) return
        // Stopping a local client cannot recall a command submitted to Core.
        const client = pendingMedia
        if (!client.mediaStarted) {
            // Failed exec can leave no exit signal to clean up this invocation.
            client.mediaRetired = true
            client.mediaStartup.stop()
            client.running = false
            client.destroy()
            if (pendingMedia === client) pendingMedia = null
            return
        }
        pendingMedia = null
        client.running = false
    }
    function send(name, data = {}) {
        if (!online) { message = "Waiting for Visus Core"; return }
        const switching = name === "app.home" || name === "app.launch"
        if (switching) {
            withdrawMedia()
            if (message === missingApp) message = ""
        }
        const media = name === "media.play" || name === "spotify.control"
        if (media) {
            // Some receivers send distinct OK presses, not auto-repeat.
            if (name === "spotify.control" && data.command === "stop" &&
                    pendingMedia?.widgetCommand && pendingMedia.widgetCommand !== "stop")
                withdrawMedia()
            if (pendingMedia || activeApp) return
            message = ""
        }
        // Keep the focus action named playpause, but send the exact intent
        // shown by its icon. Core might have to wait behind another command.
        const toggle = name === "spotify.control" && data.command === "playpause"
        if (toggle && !canToggleMusic) return
        const payload = toggle
            ? {pid: data.pid, command: music.isPlaying ? "pause" : "play"} : data
        const call = request.createObject(root, { command: ["visusctl", name, JSON.stringify(payload)] })
        if (switching) launchRequest = call
        if (name === "assistant.ask") {
            filmRequest = {id: data.id, client: call}
            call.askStartup.start()
        }
        if (name === "spotify.control") call.widgetCommand = data.command
        // Keep the action from the original icon, not the state at exit.
        if (toggle) call.toggleFailure = payload.command === "play" ? playUnconfirmed : pauseUnconfirmed
        if (media) {
            pendingMedia = call
            call.mediaStartup.start()
        }
        call.running = true
    }
    Component {
        id: request
        Process {
            id: invocation
            property bool askStarted: false
            property bool askUnconfirmed: false
            property Timer askStartup: Timer {
                interval: 5000
                onTriggered: {
                    // Guidance only. Keep the reservation and the original Back target.
                    const ask = root.filmRequest
                    if (ask?.client === invocation && root.filmOffer && ask.id === root.filmOffer &&
                        !invocation.askStarted && !invocation.running)
                        invocation.askUnconfirmed = true
                }
            }
            property string widgetCommand: ""
            property string toggleFailure: ""
            property bool mediaStarted: false
            property bool mediaRetired: false
            property bool deferredCheck: false
            property Timer mediaStartup: Timer {
                interval: 5000
                onTriggered: invocation.checkStartup()
            }
            function checkStartup() {
                deferredCheck = false
                // This is not a reply deadline. An uncertain launch stays reserved.
                if (root.pendingMedia !== invocation || mediaRetired || mediaStarted || running) return
                // mpv can cover the library before the command client settles.
                // Keep the reservation and recheck this same client on return.
                if (!widgetCommand && root.activeApp === "mpv") {
                    deferredCheck = true
                    return
                }
                const warning = widgetCommand ? root.widgetFailure :
                    "Playback request unconfirmed · Check playback before pressing OK again"
                root.withdrawMedia()
                if (!root.pendingPower) root.message = warning
            }
            onStarted: {
                if (root.filmRequest?.client === invocation) {
                    askStarted = true
                    askUnconfirmed = false
                    askStartup.stop()
                    return
                }
                if (root.pendingMedia !== invocation || mediaRetired) return
                mediaStarted = true
                mediaStartup.stop()
            }
            onExited: (code, status) => {
                if (mediaRetired) return
                if (command[1] === "app.launch" || command[1] === "app.home") {
                    if (root.launchRequest !== invocation) { destroy(); return }
                    root.launchRequest = null
                    if (command[1] === "app.launch" && status === 0 && code === 42) {
                        if (!root.pendingPower) root.message = root.missingApp
                        destroy()
                        return
                    }
                }
                if (widgetCommand || command[1] === "media.play") {
                    if (root.pendingMedia !== invocation) { destroy(); return }
                    root.pendingMedia = null
                }
                if (command[1] === "assistant.ask") {
                    // A watch restart can advertise the same ID again.
                    // Only this invocation can acknowledge or fail its Ask.
                    if (root.filmRequest?.client !== invocation) { destroy(); return }
                    if (code === 0 && status === 0) root.filmRequest = {id: root.filmRequest.id}
                    else root.withdrawFilm()
                }
                if (command[1] === "assistant.withdraw") { destroy(); return }
                // Only the still-current client reached here. Once started,
                // a failed exit cannot tell us whether the player acted.
                if ((code !== 0 || status !== 0) && !root.pendingPower)
                    root.message = mediaStarted && toggleFailure ? toggleFailure : "Action unavailable"
                destroy()
            }
        }
    }
    function eventReceived(e) {
        if (e.event === "heartbeat") return
        if (e.event === "snapshot") {
            pinReview = null
            pinsKnown = false
            if (pinWrite) pinWrite.matched = false
            localKeyRequired = e.remoteEnabled !== false
            filmOffer = e.filmOffer ?? ""
            online = true
        }
        if (e.event === "films") {
            if (!e.filmOffer && e.filmQuiet !== true) filmEnded()
            filmOffer = e.filmOffer ?? ""
        }
        if (e.preferences) Appearance.apply(e.preferences)
        if (e.photo !== undefined) photo = e.photo
        if (e.shortcuts) {
            if (!samePins(pinned, e.shortcuts)) pinReview = null
            pinned = e.shortcuts
            pinsKnown = online
            if (pinWrite) {
                pinWrite.matched = online && samePins(pinWrite.ids, pinned)
                if (!pinWrite.matched) pinWrite.uncertain = true
                pinWrite.check()
            }
        }
        if (e.layers) overlays.sync(e.layers)
        if (e.event === "signin-ok") overlays.signInOK(e.id)
        if (e.fullBrowser !== undefined) fullBrowser = e.fullBrowser
        if (e.active !== undefined) {
            launchRequest = null
            activeApp = e.active
            if (activeApp && toggleHint) message = ""
            if (activeApp && (activeApp !== "mpv" || pendingMedia?.widgetCommand)) withdrawMedia()
            else if (!activeApp && pendingMedia?.deferredCheck) pendingMedia.checkStartup()
        }
        if (e.spotifyPid !== undefined) spotifyPid = e.spotifyPid
        if (e.event === "spotify-login-prompt" && !activeApp && !spotifyPid) {
            wireless.source = ""
            navigate("home")
            wireless.setSource("AppSettings.qml", { localKeyRequired, spotifyLogin: true,
                coreOnline: Qt.binding(() => root.online) })
        }
        if (e.event === "smart-home" && !activeApp && !photo && !pendingPower && !wireless.item) {
            withdrawMedia()
            if (saving) wakeSaver()
            nowPlaying = false
            wireless.setSource("SmartHome.qml", { localKeyRequired, coreOnline: Qt.binding(() => root.online) })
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
            root.filmEnded()
            root.withdrawFilm()
            root.online = false
            root.pinReview = null
            root.pinsKnown = false
            if (root.pinWrite) root.pinWrite.matched = false
            root.launchRequest = null
            root.withdrawMedia()
            root.localKeyRequired = true
            if (root.pendingPower) root.back()
            root.filmOffer = ""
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
        onInteractiveChanged: if (interactive) root.withdrawMedia()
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
    Timer {
        id: wakeGuard
        interval: 450
        onTriggered: if (wireless.item) wireless.item.forceActiveFocus()
    }
    IdleMonitor {
        enabled: Appearance.timeout > 0 && !root.activeApp
        timeout: Math.max(1, Appearance.timeout * 60)
        onIsIdleChanged: Quickshell.execDetached(["hyprctl", "dispatch",
            isIdle ? "hl.dsp.dpms({action='off'})" : "hl.dsp.dpms({action='on'})"])
    }
    function play(index, clicked = false) {
        if (index >= 0 && index < files.count && files.status === FolderListModel.Ready) {
            const url = files.get(index, "fileUrl").toString()
            if (!clicked && library.remembered && library.remembered !== url) {
                library.restoreFile()
                return
            }
            library.currentIndex = index
            library.remembered = url
            send("media.play", { folder: page, file: files.get(index, "fileName") })
        }
    }
    function clearPower() {
        if (remotePower && online) send("power.cancel")
        remotePower = false
        pendingPower = ""
        powerTimeout.stop()
    }

    function navigate(destination) {
        youtubeChoice.visible = false
        pinReview = null
        launchRequest = null
        withdrawMedia()
        outputRequest = null
        closeOutputs()
        outputVisit = []
        ambiguousOutputs = []
        library.remembered = ""
        if (home && row === 1 && !dock) homeChoice = selected
        preferredColumn = -1
        tabReturn = 0
        nowPlaying = false
        if (saving) wakeSaver()
        returnPage = row === 1 && (page === "apps" || page === "settings") ? page : "home"
        row = 1
        page = destination
        if (page === "audio") syncOutputs()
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
            } else if (library.count && files.status === FolderListModel.Ready) {
                const step = dx ? dx * library.pageSize : dy
                library.currentIndex = Math.max(0, Math.min(library.count - 1, library.currentIndex + step))
                library.remembered = files.get(library.currentIndex, "fileUrl")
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
    function openSystemSettings(category) {
        wireless.setSource("SystemSettings.qml", { category, now: Qt.binding(() => root.now),
            coreOnline: Qt.binding(() => root.online) })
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
            if (!online || !pinsKnown || pinWrite || pinned[selected] !== action) return
            slot = selected
            navigate("pick")
            pinReview = {slot, ids: pinned.slice()}
            return
        }
        if (page === "pick" && row === 1) {
            const review = pinReview
            if (!review || !online || !pinsKnown || pinWrite ||
                    review.slot !== slot || !samePins(review.ids, pinned)) {
                back()
                message = "Review shortcuts and choose again"
                return
            }
            const ids = review.ids.slice()
            const other = ids.indexOf(action)
            if (other >= 0) ids[other] = ids[slot]
            ids[slot] = action
            pinWrite = pinClient.createObject(root, {ids})
            pinWrite.running = true
            navigate("edit")
            selected = slot
            return
        }
        if (page === "apps" && row === 1 && action === "youtube") {
            youtubeChoice.open()
            return
        }
        switch (action) {
        case "display": case "network": case "system":
            openSystemSettings(action)
            break
        case "bluetooth": wireless.setSource("Wireless.qml", {wifi: false}); break
        case "smart": case "clients":
            wireless.setSource(action === "smart" ? "SmartHome.qml" : "AppSettings.qml",
                { localKeyRequired, coreOnline: Qt.binding(() => root.online) })
            break
        case "remote":
            wireless.setSource("Remote.qml", { coreOnline: Qt.binding(() => root.online) })
            break
        case "assistant":
            wireless.setSource("AskAI.qml", {
                offer: Qt.binding(() => root.filmOffer),
                waiting: Qt.binding(() => !!root.filmRequest),
                sending: Qt.binding(() => !!root.filmRequest?.client),
                unconfirmed: Qt.binding(() => !!root.filmRequest?.client?.askUnconfirmed)
            })
            break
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
        case "output": case "hdmi": case "bluez": openOutputs(action); break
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
            // A new object retires a held press even if the old values return.
            // Close needs only a parked PID; a toggle also needs its displayed action.
            readonly property var musicTarget: root.home && root.spotifyPid && root.online &&
                activeFocus && Window.active && !root.activeApp && !root.photo && !root.pendingPower &&
                !wireless.item && !overlays.interactive && !root.saving && !wakeGuard.running
                ? {pid: root.spotifyPid, player: root.music} : null
            readonly property var toggleTarget: musicTarget && root.music?.canTogglePlaying
                ? {source: musicTarget, action: root.music.isPlaying ? "pause" : "play"} : null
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
                if (youtubeChoice.visible) {
                    youtubeChoice.keyPress(event)
                    return
                }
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
                if (root.reviewingOutputs) {
                    root.outputKey(event)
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
            // Both the single-output shortcut and the list can change
            // under a held pointer. Retire the press even on reorder/restore.
            component OutputClick: MouseArea {
                anchors.fill: parent
                required property var target
                signal confirmed()
                readonly property var intent: visible && enabled && root.audioFocused && target
                    ? {target, visit: root.outputVisit, cursor: root.outputIndex} : null
                property var held: null
                onIntentChanged: held = null
                onPressed: held = intent
                onCanceled: held = null
                onClicked: {
                    const original = held
                    held = null
                    if (original && original === intent) confirmed()
                }
            }
            Horizon {
                anchors.fill: parent
                home: root.home; dock: root.dock
                awake: !root.saving && !root.nowPlaying && !wireless.item && !root.photo && !root.activeApp
                step: root.dock ? root.dockIndex : root.selected
            }
            SettingsBackdrop {
                visible: root.page === "audio" || root.page === "power"
                category: root.page === "power" ? "power" : "audio"
            }
            Row {
                visible: root.page === "audio" && !root.reviewingOutputs
                x: 440; y: 243; spacing: 24
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 575; height: 10; radius: 5; color: "#32ffffff"
                    Rectangle {
                        width: parent.width * (root.muted ? 0 : Math.min(1, (parseInt(root.volume) || 0) / 100))
                        height: parent.height; radius: 5; color: Appearance.accent
                        Behavior on width { enabled: Appearance.animations; NumberAnimation { duration: 130 } }
                    }
                }
                Label { text: root.volume; font.pixelSize: Appearance.px(32) }
            }
            Item {
                id: outputStatus
                visible: root.page === "audio"
                x: 94; y: 807; width: 1732; height: 126
                readonly property var current: Pipewire.defaultAudioSink
                readonly property var request: root.outputRequest
                Label {
                    text: "System default"; color: Appearance.accent
                    font.pixelSize: Appearance.px(32); font.weight: Font.DemiBold
                }
                Label {
                    x: 330; width: parent.width - x
                    text: outputStatus.current ? root.outputName(outputStatus.current) : "No default output"
                    font.pixelSize: Appearance.px(32); elide: Text.ElideMiddle
                }
                Item {
                    visible: !!outputStatus.request
                    y: 66; width: parent.width; height: 54
                    Label { text: "Last request"; color: Appearance.muted }
                    Label {
                        x: 330; width: result.x - x - 40; elide: Text.ElideMiddle
                        text: outputStatus.request?.label ?? ""
                    }
                    Label {
                        id: result
                        anchors.right: parent.right
                        readonly property string problem: root.outputProblem(outputStatus.request)
                        readonly property bool applied: !problem && outputStatus.request?.node === outputStatus.current
                        text: outputStatus.request?.missing ? "No match" :
                              problem || (applied ? "Now default" : "Not current")
                        color: applied ? Appearance.accent : "#ffcc88"
                    }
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
                    visible: !root.home
                    text: Qt.formatTime(root.now, "HH:mm")
                    font.pixelSize: Appearance.px(30); font.weight: Font.Medium
                }
            }
            Column {
                id: heading
                visible: !root.dock && !root.reviewingOutputs
                x: 94; y: root.home ? 226 : root.page === "edit" || root.page === "pick" ? 184 : 211
                spacing: 12
                Label {
                    visible: root.home || root.page === "edit" || root.page === "pick"
                    text: root.home ? Qt.formatDate(root.now, "dddd, d MMMM") :
                          root.page === "edit" ? "Replace a shortcut" :
                          root.pinReview ? "Slot " + (root.slot + 1) : "Review ended · Back to shortcuts"
                    font.pixelSize: Appearance.px(26); font.weight: Font.DemiBold
                    font.letterSpacing: 1; color: Appearance.accent
                }
                Label {
                    x: -4
                    text: root.home ? Qt.formatTime(root.now, "HH:mm") : root.browsing ? root.page :
                        ({settings:"Settings",power:"Power",audio:"Audio",edit:"Quick launch",pick:"Choose app"})[root.page] ?? "Apps"
                    font.pixelSize: Appearance.px(root.home ? 132 : 72)
                    font.weight: root.home ? Font.Light : Font.DemiBold; font.letterSpacing: -3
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
                closeTarget: visible && !root.nowPlaying ? content.musicTarget : null
                toggleTarget: visible && !root.nowPlaying ? content.toggleTarget : null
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
                visible: !root.browsing && !root.home && !root.reviewingOutputs
                columns: root.tileColumns
                spacing: root.compact ? 18 : 24
                Repeater {
                    model: root.tiles
                    MenuTile {
                        required property var modelData
                        required property int index
                        width: (1744 - (root.tileColumns - 1) * parent.spacing) / root.tileColumns
                        height: parent.fourRows ? 148 : root.compact ? 182 : 190
                        entry: modelData
                        page: root.page
                        enabled: root.page !== "apps" || modelData.action !== "youtube" ||
                            (youtubeChoice.eligible && !youtubeChoice.visible)
                        chosen: root.row === 1 && root.selected === index
                        onActivated: root.choose(1, index, modelData.action)
                        OutputClick {
                            visible: root.page === "audio" && index >= 3
                            target: modelData.action
                            onConfirmed: root.choose(1, index, modelData.action)
                        }
                    }
                }
            }

            Label {
                visible: root.browsing && library.currentIndex >= 0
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
                // FolderListModel can reset the whole list on a single arrival.
                property string remembered: ""
                function restoreFile() {
                    if (!root.browsing || files.status !== FolderListModel.Ready) return
                    if (!count) { remembered = ""; return }
                    currentIndex = remembered ? files.indexOf(remembered) : 0
                    if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
                }
                onCountChanged: Qt.callLater(restoreFile)
                delegate: Panel {
                    required property string fileName
                    required property url fileUrl
                    required property int index
                    width: library.width; height: 98; radius: 20
                    highlighted: root.row === 1 && ListView.isCurrentItem
                    scale: 1
                    Glyph { x: 32; anchors.verticalCenter: parent.verticalCenter; width: 42; name: root.page }
                    Label { x: 100; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 132; text: fileName; font.pixelSize: Appearance.px(33); elide: Text.ElideMiddle }
                    MouseArea {
                        anchors.fill: parent
                        // A resort can reuse this pressed delegate for another file
                        // without canceling the click. Even A → B → A retires it.
                        readonly property var intent: visible && enabled && root.online &&
                            content.activeFocus && Window.active && !overlays.interactive &&
                            files.status === FolderListModel.Ready && index >= 0 && index < files.count
                            ? { folder: root.page, slot: index, name: fileName, url: fileUrl.toString() } : null
                        property var held: null
                        function matches(item) {
                            return item && item === intent && files.get(item.slot, "fileName") === item.name &&
                                files.get(item.slot, "fileUrl").toString() === item.url
                        }
                        onIntentChanged: held = null
                        onPressed: held = matches(intent) ? intent : null
                        onCanceled: held = null
                        onClicked: {
                            const original = held
                            held = null
                            if (matches(original)) root.play(original.slot, true)
                        }
                    }
                }
                Label {
                    visible: !files.count
                    text: "No supported files in /home/tv/" + root.page
                    color: "#d2ddeb"; font.pixelSize: Appearance.px(34)
                }
            }

            Label {
                x: 94
                y: root.dock ? 625 : root.home ? 485 : root.page === "apps" ? 1007 : 969
                width: Math.min(1400, parent.width - x - 88)
                text: root.browsing && library.count && library.currentIndex < 0
                      ? "File removed · Down to select another" : root.pinHint || root.toggleHint || root.message ||
                        (youtubeChoice.eligible && !youtubeChoice.visible && root.row === 1 &&
                         root.tiles[root.selected]?.action === "youtube" ? youtubeChoice.tileHint : "")
                visible: !root.reviewingOutputs
                color: root.pendingPower ? "#ffcc7b" : "#c2eaff"
            }
            Item {
                visible: root.reviewingOutputs
                anchors.fill: parent
                MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons }
                Label {
                    x: 94; y: 162; font.pixelSize: Appearance.px(62); font.weight: Font.DemiBold
                    text: root.outputKind === "hdmi" ? "Choose HDMI" :
                          root.outputKind === "bluez" ? "Choose Bluetooth" : "Choose output"
                }
                Label {
                    x: 96; y: 256; color: Appearance.muted
                    text: "Letters identify outputs for this visit only, not physical ports."
                }
                Rectangle {
                    x: 1550; y: 175; width: 278; height: 84; radius: 42
                    color: root.outputIndex < 0 ? Appearance.accent : "#182841"
                    Label {
                        anchors.centerIn: parent; text: "Back"; font.weight: Font.DemiBold
                        color: root.outputIndex < 0 ? "#0a1923" : "#f6f9ff"
                    }
                    MouseArea { anchors.fill: parent; onClicked: root.closeOutputs() }
                }
                Repeater {
                    // Index the original records; a QVariant model can copy them.
                    model: Math.min(3, root.outputRows.length - root.outputTop)
                    Rectangle {
                        id: option
                        required property int index
                        readonly property var entry: root.outputRows[root.outputTop + index]
                        readonly property bool chosen: root.outputTop + index === root.outputIndex
                        readonly property string problem: root.outputProblem(entry)
                        readonly property string hint: root.outputHint(entry)
                        x: 94; y: 326 + index * 136; width: 1732; height: 118; radius: 22
                        border.width: chosen ? 4 : 1
                        border.color: chosen ? Appearance.accent : "#284158"
                        color: chosen ? "#14363f" : "#111e33"
                        Rectangle {
                            x: 25; y: 23; width: 90; height: 72; radius: 18
                            color: option.chosen ? Appearance.accent : "#293d56"
                            Label {
                                anchors.centerIn: parent
                                text: option.entry?.tag ?? ""
                                font.pixelSize: Appearance.px(34); font.weight: Font.Bold
                                color: option.chosen ? "#071d22" : Appearance.accent
                            }
                        }
                        Label {
                            x: 135; y: option.hint ? 15 : 36; width: 1100; elide: Text.ElideMiddle
                            font.pixelSize: Appearance.px(34); font.weight: Font.DemiBold
                            text: option.entry?.title ?? ""
                        }
                        Label {
                            x: 135; y: 66; width: 1150; font.pixelSize: Appearance.px(25)
                            color: Appearance.muted; text: option.hint
                        }
                        Label {
                            anchors.right: parent.right; anchors.rightMargin: 36
                            anchors.verticalCenter: parent.verticalCenter
                            font.pixelSize: Appearance.px(26); font.weight: Font.Medium
                            color: option.problem ? "#ffcc88" : Appearance.accent
                            text: option.problem || (outputStatus.current === option.entry?.node ? "System default" :
                                  root.outputRequest === option.entry ? "Last request" : option.chosen ? "OK to request" : "")
                        }
                        OutputClick {
                            target: option.problem ? null : option.entry
                            onConfirmed: root.requestOutput(option.entry, root.outputKind)
                        }
                    }
                }
                Label {
                    x: 94; y: 960; color: Appearance.muted
                    text: root.outputIndex < 0 ? "Down to select   ·   Back to cancel" :
                          root.outputProblem(root.outputRows[root.outputIndex]) ? "No request   ·   Back to review outputs" :
                          "Up / Down to select   ·   OK to request   ·   Back to cancel"
                }
                Label {
                    anchors.right: parent.right; anchors.rightMargin: 94; y: 960
                    color: Appearance.muted
                    text: root.outputIndex < 0 ? root.outputRows.length + " listed" :
                          (root.outputIndex + 1) + " of " + root.outputRows.length
                }
                Row {
                    visible: root.outputRows.length > 3
                    x: 1400; y: 168; spacing: 12
                    Repeater {
                        model: ["↑", "↓"]
                        Label {
                            required property int index
                            required property string modelData
                            text: modelData; width: 64; height: 94
                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                            font.pixelSize: Appearance.px(46); color: Appearance.accent
                            MouseArea { anchors.fill: parent; onClicked: root.moveOutput(index ? 1 : -1) }
                        }
                    }
                }
            }
            YouTubeChoice {
                id: youtubeChoice
                anchors.fill: parent; z: 7
                eligible: root.page === "apps" && root.online && content.activeFocus && Window.active &&
                    !root.activeApp && !root.photo && !root.pendingPower && !wireless.item &&
                    !overlays.interactive && !root.saving && !wakeGuard.running
                onOfficial: root.send("app.launch", {id: "youtube"})
                onHome: root.send("app.home")
            }
            NowPlaying {
                id: playerView
                anchors.fill: parent; z: 8
                visible: root.nowPlaying
                toggleTarget: visible ? content.toggleTarget : null
                Label {
                    x: 144; y: 932
                    visible: root.message === root.widgetFailure || !!root.toggleHint
                    text: root.toggleHint || root.widgetFailure
                    color: "#c2eaff"
                }
                player: root.music
                onActionsChanged: {
                    const command = root.pendingMedia?.widgetCommand
                    if (visible && command && !actions.includes(command)) root.withdrawMedia()
                }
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
                visible: wakeGuard.running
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
                // A Smart Home shortcut can open this during wake.
                // Keep burst keys on the guarded canvas until quiet.
                enabled: !wakeGuard.running
                onItemChanged: if (!item) root.withdrawFilm()
                onLoaded: if (enabled) item.forceActiveFocus()
                onStatusChanged: if (status === Loader.Error) root.message = "Cannot open this section"
                Connections {
                    target: wireless.item
                    ignoreUnknownSignals: true
                    function onAsk(mood) {
                        if (!root.online || !root.filmOffer || root.filmRequest) return
                        root.send("assistant.ask", {id: root.filmOffer, mood})
                    }
                    function onWithdraw() { root.withdrawFilm() }
                    function onOpenWifi() { wireless.setSource("Wireless.qml", {wifi:true}) }
                    function onPreferencesChangedByUser(values) { Appearance.apply(values) }
                    function onClosed(goHome) {
                        if (!goHome && wireless.item?.wifi === true) {
                            // Wi-Fi is a child of Network. Back returns
                            // to its first row, not the Settings grid.
                            root.openSystemSettings("network")
                            return
                        }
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
