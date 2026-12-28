import QtQuick
import Quickshell.Io

FocusScope {
    id: view
    signal closed(bool goHome)
    readonly property bool promptActive: !!dialog
    property var state: ({ apps: [], server: "", localInstalled: false })
    property string dialog: ""
    property bool editingAddress: false
    property bool localKeyRequired: false
    required property bool coreOnline
    property bool spotifyLogin: false
    property string notice: ""
    property string action: ""
    property int choice: 0
    readonly property bool inControl: coreOnline && visible && activeFocus && Window.active
    onInControlChanged: if (!inControl && dialog === "reset") choice = 0
    // One review owns its optional hold and its own stdin client. A launch
    // request is reserved before started, independent of Process.running.
    property var serverReview: null
    readonly property bool serverPrompt: inControl && dialog === "server" && server.activeFocus &&
        !editingAddress && !request.running
    onServerPromptChanged: if (!serverPrompt) cancelServerReview()
    onLocalKeyRequiredChanged: cancelServerReview()
    function cancelServerReview() {
        const save = serverReview
        if (!save) return
        if (save.issued) {
            // Do not close a changed dialog on a late response. The write
            // cannot be recalled; keep the slot until the client exits.
            save.discard = true
            return
        }
        serverReview = null
        notice = ""
        if (save.hold.running) save.hold.running = false
        save.destroy()
    }
    function reviewServer(url, localKey) {
        if (!serverPrompt || serverReview?.saving) return
        if (serverReview && !localKey) return
        cancelServerReview() // F12 is independent of an outstanding hold.
        const save = serverClient.createObject(view, {
            address: url, protectedSave: localKeyRequired, needsHold: localKeyRequired && !localKey
        })
        serverReview = save
        if (save.needsHold) {
            notice = "Release OK and wait for the G20S prompt…"
            save.hold.startup.start()
            save.hold.running = true
        } else save.submit()
    }
    Component {
        id: serverClient
        Process {
            id: save
            required property string address
            required property bool protectedSave
            required property bool needsHold
            property bool approved: false
            property bool saving: false
            property bool issued: false
            property bool discard: false
            property var reply: null

            function current() {
                return view.serverReview === save && view.serverPrompt &&
                    view.localKeyRequired === protectedSave && server.text.trim() === address
            }
            function refuse() {
                if (view.serverReview !== save || issued) return
                view.cancelServerReview()
                view.notice = "Address not sent. Review it and confirm again."
            }
            function submit() {
                if (saving || !current() || (needsHold && !approved)) return
                saving = true
                view.notice = ""
                startup.start()
                running = true
            }

            // These timers cover failed exec only, not the physical hold.
            property Process hold: Process {
                command: ["visus-jellyfin-approval"]
                property bool ready: false
                property bool launched: false
                property Timer startup: Timer {
                    interval: 5000
                    onTriggered: if (!save.hold.launched && !save.saving) save.refuse()
                }
                onStarted: { launched = true; startup.stop() }
                stdout: SplitParser {
                    onRead: line => {
                        if (line !== "ready" || !save.current() || save.saving) return
                        save.hold.ready = true
                        view.notice = "Hold G20S OK for 2–6 seconds, then release to " +
                            (save.address ? "save" : "clear") + " the server.   Back   Cancel"
                    }
                }
                onExited: (code, status) => {
                    if (view.serverReview !== save || save.saving) return
                    if (!ready || code !== 0 || status !== 0 || !save.current()) {
                        save.refuse()
                        return
                    }
                    save.approved = true
                    save.submit()
                }
            }

            command: ["visusctl", "app.server"]
            stdinEnabled: true
            property Timer startup: Timer { interval: 5000; onTriggered: save.refuse() }
            onStarted: {
                if (view.serverReview !== save || !saving || issued) return
                startup.stop()
                if (!current() || (needsHold && !approved)) { refuse(); return }
                issued = true
                write(JSON.stringify({url: address}) + "\n")
                stdinEnabled = false
            }
            stdout: SplitParser {
                onRead: line => {
                    if (view.serverReview !== save || !save.issued) return
                    try { save.reply = JSON.parse(line) } catch (_) { save.reply = null }
                }
            }
            onExited: (code, status) => {
                if (view.serverReview !== save || !saving) return
                if (!issued) { refuse(); return }
                const show = !discard && current()
                // Back can dismiss the dialog after submission. Only this
                // client's readback can settle the row, not the old address
                // or the value we tried to write. Never reopen the dialog.
                const known = code === 0 && status === 0 && Array.isArray(reply?.apps) &&
                    typeof reply.server === "string"
                view.state = Object.assign({}, view.state, {server: known ? reply.server : null})
                view.serverReview = null
                if (show && known && reply.server === address) {
                    view.cancel()
                    view.state = reply
                    view.notice = address ? "Jellyfin address saved. Open Jellyfin to connect."
                                          : "Jellyfin address cleared. Choose a server in Jellyfin."
                } else if (show) view.notice = "Save not confirmed. Check the Jellyfin server setting."
                destroy()
            }
        }
    }
    readonly property bool chromePrompt: inControl && localKeyRequired &&
        dialog === "app" && canSignIn && choices[choice] === "signin" &&
        !!selected?.installed && !request.running
    readonly property bool canSignIn: spotify || ["prime", "disney", "joyn"].includes(selected?.id)
    readonly property string signInTarget: chromePrompt ? selected.id : ""
    property Process approval: null
    onSignInTargetChanged: stopApproval()
    function stopApproval() {
        const client = approval
        if (!client) return
        approval = null
        notice = ""
        client.startup.stop()
        client.running = false
        client.destroy()
    }
    Component {
        id: signInCheck
        Process {
            id: check
            // The shared helper confirms a hold, not an app identity.
            required property string appId
            property bool launched: false
            property bool ready: false
            command: ["visus-spotify-approval"]

            function current() {
                return view.approval === check && view.chromePrompt && view.signInTarget === appId
            }
            function finish(accepted) {
                if (!current()) return
                const id = appId
                view.stopApproval()
                if (accepted) view.signIn(id)
                else view.notice = "No remote confirmation. Press OK to retry, or Back to cancel."
            }

            // Failed exec may never emit exited. Don't time out a running
            // helper while it waits for the receiver or physical hold.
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
                    if (line !== "ready" || !check.launched || !check.current()) return
                    check.ready = true
                    view.notice = "Hold OK on the G20S for 2 seconds, then release to open Chrome.   Back   Cancel"
                }
            }
            onExited: (code, status) => finish(ready && code === 0 && status === 0)
        }
    }
    readonly property var selected: state.apps[list.currentIndex - 1] ?? null
    readonly property bool canReset: !!selected?.profile && state.active !== selected.id
    readonly property bool spotify: selected?.id === "spotify"
    readonly property var choices: {
        if (dialog === "reset") return ["cancel", "archive"]
        const items = ["open"]
        if (canSignIn && state.active !== selected.id) items.push("signin")
        if (spotify && state.active !== "spotify") items.push("original")
        if (canReset) items.push("reset")
        return items
    }

    function signIn(appId) {
        if (!canSignIn || selected.id !== appId) return
        if (appId === "spotify") call("app.spotifySignIn", {})
        else call("app.chromeSignIn", {id: appId})
    }
    function call(name, payload) {
        if (request.running || serverReview || name === "app.server") return
        notice = ""
        action = name
        request.command = payload ? ["visusctl", name, JSON.stringify(payload)] : ["visusctl", name]
        request.running = true
    }
    function cancel() {
        stopApproval()
        cancelServerReview()
        editingAddress = false
        dialog = ""
        notice = serverReview?.issued ? "Request submitted. Check the Jellyfin server setting." : ""
        choice = 0
        keys.forceActiveFocus()
    }
    function select(index) {
        if (request.running || serverReview || dialog || !state.apps.length) return
        list.currentIndex = index
        notice = ""
        if (!index) {
            if (state.active === "jellyfin") { notice = "Close Jellyfin first."; return }
            dialog = "server"
            server.text = state.server ?? ""
            server.forceActiveFocus()
            server.selectAll()
        } else if (selected) {
            dialog = "app"
            choice = 0
        } else notice = "Choose Videos or Music in Apps to browse local files."
    }
    function accept(localKey = false) {
        if (!coreOnline || (dialog === "reset" && !inControl)) return
        if (request.running || serverReview?.saving) return
        if (chromePrompt && !localKey) {
            if (approval) return
            const client = signInCheck.createObject(view, { appId: signInTarget })
            if (!client) { notice = "Check unavailable. Press OK to retry, or Back to cancel."; return }
            approval = client
            notice = "Release OK and wait for the G20S prompt…"
            client.startup.start()
            client.running = true
            return
        }
        if (localKeyRequired && !localKey && ((dialog === "app" && choices[choice] === "signin") ||
                (dialog === "reset" && choice === 1))) {
            notice = "Press F12 on the TV keyboard to confirm"
            return
        }
        if (!dialog) { select(list.currentIndex); return }
        if (dialog === "server") {
            if (!inControl || editingAddress) return
            const url = server.text.trim()
            if (url && !/^https?:\/\/[a-zA-Z0-9._:\[\]-]+(\/[a-zA-Z0-9._~\/-]*)?$/.test(url)) {
                notice = "Use http:// or https:// without credentials, query or fragment."
                return
            }
            reviewServer(url, localKey)
        } else if (dialog === "app") {
            if (choices[choice] === "reset" && canReset) { choice = 0; dialog = "reset" }
            else if (!selected.installed) notice = "Client not installed."
            else if (choices[choice] === "signin") {
                if (localKey) stopApproval()
                signIn(selected.id)
            } else if (choices[choice] === "original") call("app.launch", {id: "spotify", original: true})
            else call("app.launch", {id: selected.id})
        } else if (choice === 1) call("app.reset", {id: selected.id, confirm: true})
        else cancel()
    }
    Component.onCompleted: if (coreOnline) call("app.status")
    Timer {
        // An interrupted first read leaves no row to select. Retry
        // only discovery; never replay a save, launch or reset.
        interval: 1500
        running: view.coreOnline && !request.running && !view.state.apps.length
        onTriggered: view.call("app.status")
    }
    Process {
        id: request
        stdout: StdioCollector {
            onStreamFinished: {
                let result = null
                try { result = JSON.parse(text) } catch (_) {}
                if (!result || !Array.isArray(result.apps)) {
                    view.notice = view.action === "app.status" ? "Applications unavailable. Retrying…" :
                        "Could not complete the request. Check the address and close any running client."
                    return
                }
                const index = list.currentIndex
                view.cancel()
                view.state = result
                list.currentIndex = Math.max(0, index)
                if (view.spotifyLogin && view.action === "app.status") {
                    view.spotifyLogin = false
                    const spotifyIndex = result.apps.findIndex(app => app.id === "spotify")
                    if (spotifyIndex >= 0 && !result.active) {
                        list.currentIndex = spotifyIndex + 1
                        view.dialog = "app"
                        view.choice = view.choices.indexOf("signin")
                    }
                }
                if (view.action === "app.launch" || view.action === "app.spotifySignIn" || view.action === "app.chromeSignIn") view.closed(true)
                else if (view.action === "app.reset") view.notice = "Previous profile archived. Open the app to sign in again."
            }
        }
    }
    Item { id: keys; focus: true }
    Keys.onPressed: event => {
        event.accepted = true
        if (event.key === Qt.Key_Home) { stopApproval(); cancelServerReview(); closed(true); return }
        if (editingAddress) {
            addressBoard.keyPress(event)
            return
        }
        if (event.key === Qt.Key_F12 && !event.isAutoRepeat) { accept(true); return }
        if (event.key === Qt.Key_Back || event.key === Qt.Key_Escape ||
            (event.key === Qt.Key_Backspace && dialog !== "server")) {
            if (dialog) cancel()
            else closed(false)
        } else if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select].includes(event.key)) {
            if (!event.isAutoRepeat) accept()
        } else if (dialog !== "server" && !request.running) {
            const next = event.key === Qt.Key_Down || event.key === Qt.Key_Right
            const prev = event.key === Qt.Key_Up || event.key === Qt.Key_Left
            if (dialog && (prev || next)) {
                if (dialog === "reset" && !inControl) return
                stopApproval()
                notice = ""
                choice = Math.max(0, Math.min(choices.length - 1, choice + (next ? 1 : -1)))
            }
            else if (next) list.incrementCurrentIndex()
            else if (prev) list.decrementCurrentIndex()
        } else event.accepted = false
    }

    component Caption: Text {
        color: "#edf5ff"
        font.pixelSize: Appearance.px(32)
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }
    SettingsBackdrop { category: "clients" }
    MouseArea { anchors.fill: parent }
    Glyph { x: 98; y: 80; width: 75; name: "apps"; tint: Appearance.accent }
    Caption { x: 206; y: 74; text: "Applications"; font.pixelSize: Appearance.px(58); font.weight: Font.DemiBold }
    ListView {
        id: list
        x: 80; y: 205; width: 1760; height: 730; clip: true; spacing: 16
        model: view.state.apps.length ? view.state.apps.length + 2 : 0
        delegate: Panel {
            required property int index
            readonly property var app: view.state.apps[index - 1] ?? null
            width: list.width; height: 107; scale: 1
            highlighted: ListView.isCurrentItem && !view.dialog
            Caption {
                x: 38; width: 655; anchors.verticalCenter: parent.verticalCenter; font.bold: true
                text: !index ? "Jellyfin server" : app?.name ?? "Local video & music"
            }
            Caption {
                x: 700; width: 1020; anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Text.AlignRight
                text: !index ? view.serverReview?.issued ? "Checking change…" :
                      view.state.server == null ? "Check client settings" : view.state.server || "Set address" :
                      !app ? view.state.localInstalled ? "mpv   ·   Installed" : "mpv unavailable" :
                      !app.installed ? "Not installed" : view.state.active === app.id ? "Running" :
                      (app.id === "jellyfin" ? "Native" : "Chrome") + (app.profile ? "   ·   Saved profile" : "   ·   Ready")
            }
            MouseArea { anchors.fill: parent; onClicked: view.select(index) }
        }
    }
    Rectangle {
        anchors.fill: parent; visible: !!view.dialog; color: "#da030915"
        MouseArea { anchors.fill: parent; onClicked: view.cancel() }
        Caption {
            x: 190; y: view.editingAddress ? 95 : 270; width: 1540; font.pixelSize: Appearance.px(54); font.bold: true
            text: view.dialog === "server" ? "Jellyfin server" : (view.dialog === "reset" ? "Start a fresh profile for " : "") + (view.selected?.name ?? "")
        }
        Caption {
            x: 190; y: view.editingAddress ? 185 : 370; width: 1540; height: 148; wrapMode: Text.Wrap; color: Appearance.muted
            text: view.dialog === "server" && view.state.server == null ?
                  "Saved address unknown. Check Jellyfin settings. Saving a blank address clears it.\nOnly use a trusted server. HTTP sends data unencrypted." :
                  view.dialog === "server" ? "Only use a trusted Jellyfin server. HTTP sends data unencrypted.\nExample: https://media.example.org  ·  Clear to choose in Jellyfin." :
                  view.dialog === "reset" ? "Your previous profile, including local sign-ins, will be archived on this TV. This will not revoke sessions on the server. Sign out in the app first to revoke access." :
                  view.spotify && view.state.active === "spotify" ?
                      "Spotify is open. Go Home, then Menu → Close Spotify. Return here for Sign in with Chrome or Open original." :
                  view.spotify && view.choices[view.choice] === "signin" ?
                      "Choose Continue with Google on accounts.spotify.com. Right opens the keyboard. Once Spotify shows your account, use Menu → Return to Spotify. Google may stay signed in on this TV." :
                  view.choices[view.choice] === "signin" ?
                      "Choose Sign in on the official site. Check the address and focused field before typing. Up/Down moves focus. Right opens the masked keyboard. After login, press Home and reopen the app." :
                  view.spotify && view.choices[view.choice] === "original" ?
                      "Open original keeps the Spotify profile and turns off TV navigation until Stop. Use the air mouse or phone touchpad." :
                  view.spotify ? "Open app for TV controls. For Google, choose Sign in with Chrome. Keep the existing profile." :
                  "Use the account menu inside the app to sign in or out." + (view.canReset ? "\nTo start over on this TV, choose Fresh profile." : "")
        }
        Panel {
            x: 190; y: 550; width: 1540; height: 110; highlighted: true; visible: view.dialog === "server" && !view.editingAddress
            TextInput {
                id: server
                onTextChanged: view.cancelServerReview()
                // TextInput normally consumes Home as a cursor command.
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Home) {
                        event.accepted = true
                        view.cancelServerReview()
                        view.closed(true)
                    }
                }
                anchors.fill: parent; anchors.margins: 28; maximumLength: 512
                color: "white"; font.pixelSize: Appearance.px(38); clip: true; selectByMouse: true
                Keys.onDownPressed: event => {
                    if (event.isAutoRepeat || request.running) return
                    view.notice = ""
                    view.editingAddress = true
                    addressBoard.query = server.text
                    keys.forceActiveFocus()
                }
                Keys.onReturnPressed: event => { if (!event.isAutoRepeat) view.accept() }
                Keys.onEnterPressed: event => { if (!event.isAutoRepeat) view.accept() }
            }
        }
        Text {
            x: 190; y: 680; width: 1540; height: 235
            visible: !!view.serverReview?.needsHold && !view.serverReview.issued
            color: "white"; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
            font.pixelSize: Appearance.px(32); fontSizeMode: Text.Fit; minimumPixelSize: 22
            text: view.serverReview?.address || "Clear the saved address and choose a server in Jellyfin"
        }
        AddressKeyboard {
            id: addressBoard
            visible: view.editingAddress
            onCancel: {
                view.editingAddress = false
                server.forceActiveFocus()
            }
            onSubmit: text => {
                server.text = text
                view.editingAddress = false
                server.forceActiveFocus()
                server.cursorPosition = server.length
            }
        }
        Row {
            x: 190; y: 550; spacing: 40; visible: view.dialog !== "server"
            Repeater {
                model: view.choices
                delegate: Panel {
                    required property int index
                    required property string modelData
                    width: (1540 - 40 * (view.choices.length - 1)) / view.choices.length; height: 110; highlighted: view.choice === index
                    Caption {
                        anchors.centerIn: parent
                        width: parent.width - 26; horizontalAlignment: Text.AlignHCenter
                        fontSizeMode: Text.HorizontalFit; minimumPixelSize: 22
                        text: ({open: "Open app", signin: "Sign in with Chrome", original: "Open original", reset: "Fresh profile",
                                cancel: "Cancel", archive: "Archive and reset"})[parent.modelData]
                    }
                    MouseArea { anchors.fill: parent; onClicked: { view.choice = index; view.accept() } }
                }
            }
        }
    }
    Caption {
        x: 95; y: 937; width: 1720; color: Appearance.accent
        visible: !view.editingAddress
        text: !view.coreOnline ? "Waiting for Visus Core · Back to cancel" :
              request.running || view.serverReview?.saving ? "Working…" : view.notice || (view.dialog === "app" && view.choices[view.choice] === "signin" && view.localKeyRequired ?
              "OK   Start G20S confirmation      F12   Open Chrome      Back   Cancel" : view.dialog === "server" ?
              "↓   Keyboard      " + (view.localKeyRequired ? "OK   Start G20S confirmation      F12" : "OK") + "   Save      Back   Cancel" :
              "")
    }
}
