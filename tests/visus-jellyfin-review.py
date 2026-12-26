"""Jellyfin address handoff only. Private seat, inert approvals and stdin counters."""
import asyncio
import os
import re
import shutil

from visus_wayland import DASHBOARD, run


async def check(tv, reply=None):
    root = tv.root
    for name in ("Panel.qml", "Glyph.qml", "Appearance.qml", "AddressKeyboard.qml",
                 "SettingsBackdrop.qml", "light/clients.jpg"):
        (root / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(DASHBOARD / name, root / name)
    helper = root / "fixture-hold"
    helper.write_text("""#!/bin/sh
[ "$#" = 0 ] || exit 1
echo hold >> calls
echo ready
sleep 2.1
""")
    helper.chmod(0o700)
    if reply:
        os.mkfifo(root / "gate")
    consumer = root / "fixture-input"
    consumer.write_text("""#!/bin/sh
[ "$#" = 1 ] || { echo unexpected >> calls; exit 1; }
server='"https://fixture.invalid/"'
case "$1" in
 app.status) echo status >> calls ;;
 app.server)
    IFS= read -r line || exit 1
    case "$line" in
        '{"url":"https://fixture.invalid/"}') echo saved >> calls ;;
        '{"url":"https://fixture.invalid/x"}') echo changed >> calls; server='"https://fixture.invalid/x"' ;;
        '{"url":""}') echo cleared >> calls; server='""' ;;
        *) echo mismatch >> calls; exit 1 ;;
    esac
    if [ -p gate ]; then
        IFS= read -r result < gate
        case "$result" in
            lost) exit 1 ;;
            null) server=null ;;
        esac
    fi ;;
 *) echo unexpected >> calls; exit 1 ;;
esac
printf '{"server":%s,"apps":[{"name":"Fixture","id":"jellyfin","installed":false}]}\n' "$server"
""")
    consumer.chmod(0o700)
    source = (DASHBOARD / "AppSettings.qml").read_text()

    def replace(old, new):
        nonlocal source
        assert source.count(old) == 1, old
        source = source.replace(old, new)

    replace('"visus-jellyfin-approval"', f'"{helper}"')
    replace('"visus-spotify-approval"', f'"{root}/unused"')
    assert source.count('"visusctl"') == 3
    source = source.replace('"visusctl"', f'"{consumer}"')
    assert "visus-" not in source and "visusctl" not in source
    replace("view.state = result", 'view.state = result; console.log("fixture loaded")')
    replace("x: 700; width: 1020", "id: statusText; x: 700; width: 1020")
    replace("readonly property var app:", "property alias description: statusText.text\n            readonly property var app:")
    replace("x: 190; y: view.editingAddress ? 185", "id: guidance; x: 190; y: view.editingAddress ? 185")
    replace("if (event.key === Qt.Key_F12", """if (event.key === Qt.Key_F7) { localKeyRequired = !localKeyRequired; return }
        if (event.key === Qt.Key_F6) {
            const row = list.itemAtIndex(0)
            function kind(text) {
                if (text === "Checking change…") return "pending"
                if (text === "https://fixture.invalid/x") return "new"
                if (text === "Check client settings") return "unknown"
                if (text === "Set address") return "clear"
                return "unexpected"
            }
            if (!dialog && row.visible) console.log("fixture row", kind(row.description))
            if (dialog === "server" && server.visible && guidance.visible && !guidance.truncated) {
                const marked = guidance.text.includes("Saved address unknown") && guidance.text.includes("blank")
                console.log("fixture editor", server.length ? kind(server.text) : marked ? "unknown" : "clear")
            }
            return
        }
        if (event.key === Qt.Key_F12""")
    replace("id: view\n", """id: view
    property int trial: 0
    property var oldHold: null
    property var oldClient: null
    signal cover()
    onServerReviewChanged: if (!serverReview && trial) console.log("fixture retired", trial)
    function replay() {
        const owner = serverReview, before = notice
        oldHold.hold.startup.triggered()
        oldHold.hold.started()
        oldHold.hold.ready = true
        oldHold.hold.exited(0, 0)
        if (oldClient) {
            oldClient.started()
            oldClient.startup.triggered()
            oldClient.exited(0, 0)
        }
        if (serverReview !== owner || notice !== before || !owner.current()) throw Error("Obsolete callback")
        console.log("fixture replay", trial)
    }
""")
    if not reply:
        # Keep expired fixture objects to inject late signals during a new
        # review. The two missing programs really do not exist.
        replace("serverReview = save", f"""
        trial++
        serverReview = save
        if (trial === 3 || trial === 15) save.hold.command = ["{root}/missing-hold"]
        if (trial === 5) save.command = ["{root}/missing-input"]""")
        replace("save.destroy()", """if (trial === 3) oldHold = save
        else if (trial === 5) oldClient = save
        else save.destroy()""")
        replace("save.hold.ready = true", """if (view.trial === 4 || view.trial === 6) view.replay()
                        save.hold.ready = true
                        console.log("fixture ready", view.trial)""")
        replace("if (view.serverReview !== save || !saving || issued) return", """
                if (view.serverReview === save && !issued) {
                    console.log("fixture started", view.trial)
                    switch (view.trial) {
                    case 6: view.replay(); view.accept(true); break
                    case 7: view.cancel(); break
                    case 8: server.insert(server.length, "x"); server.remove(server.length - 1, server.length); break
                    case 9: view.cover(); break
                    case 10: view.coreOnline = false; view.coreOnline = true; break
                    case 11: view.editingAddress = true; view.editingAddress = false; break
                    case 12: view.localKeyRequired = true; view.localKeyRequired = false; break
                    }
                }
                if (view.serverReview !== save || !saving || issued) return""")
        replace("issued = true", 'issued = true; console.log("fixture write", view.trial)')
        replace("stdinEnabled = false", "stdinEnabled = false; if (view.trial === 6) save.started()")
        replace("if (dialog) cancel()", 'if (dialog) { console.log("fixture Back", trial); cancel() }')
    else:
        # Retain this retired process and replay its result on the next
        # open. It must not close the editor or resurrect the old value.
        replace("serverReview = save", "trial++; serverReview = save")
        replace("                destroy()", "                view.oldClient = save")
        replace("server.selectAll()", """server.selectAll()
            if (oldClient) {
                oldClient.reply = {apps: [], server: "obsolete"}
                oldClient.exited(0, 0)
                console.log("fixture late exit")
            }""")

    (root / "AppSettings.qml").write_text(source)
    (root / "shell.qml").write_text("""import QtQuick
import Quickshell
ShellRoot {
    FloatingWindow {
        fullscreen: true; visible: true
        Item { id: other }
        AppSettings {
            id: panel; anchors.fill: parent; focus: true
            coreOnline: true; localKeyRequired: true
            onCover: { other.forceActiveFocus(); panel.forceActiveFocus() }
        }
    }
}
""")
    tv.start("wtype", "-s", "90000")
    tv.start("qs", "--path", str(root / "shell.qml"))

    def messages():
        return (root / "log").read_text(errors="replace")

    async def marker(value):
        await tv.wait_for(lambda: "fixture " + value in messages())

    def calls():
        return (root / "calls").read_text().splitlines()

    keys = tv.keys
    await marker("loaded")
    if reply:
        await keys("Return", "End", "x", "F12")
        await tv.wait_for(lambda: calls() == ["status", "changed"])
        await keys("Escape", "F6")
        await marker("row pending")
        fd = os.open(root / "gate", os.O_NONBLOCK | os.O_WRONLY)
        try:
            os.write(fd, (reply + "\n").encode())
        finally:
            os.close(fd)
        await marker("retired 1")
        await keys("F6", "Return", "F6")
        expected = "new" if reply == "success" else "unknown"
        assert "fixture late exit" in messages()
        assert re.findall(r"fixture row (\w+)", messages()) == ["pending", expected]
        assert re.findall(r"fixture editor (\w+)", messages()) == [expected]
        assert calls() == ["status", "changed"]
        print("After submission, Back then", reply, "readback:", expected)
    else:
        async def review(number, *buttons):
            await keys(*buttons)
            if number in (3, 5):
                # The two real missing-exec watchdogs are five seconds;
                # start the normal five-second assertion with margin.
                await asyncio.sleep(1)
            await marker(f"retired {number}")

        await review(1, "Return", "Return")  # protected Save
        assert calls() == ["status", "hold", "saved"]
        await keys("Return")
        # No injected delay: report the actual ordering. Escape after a
        # write cannot revoke it. Trial 7 separately forces pre-write Back.
        burst = await asyncio.create_subprocess_exec(
            "wtype", "-P", "F12", "-p", "F12", "-P", "Escape", "-p", "Escape", env=tv.env)
        assert await burst.wait() == 0
        await marker("retired 2")
        trace = re.findall(r"fixture (started|Back|write) 2\b", messages())
        if "write" in trace:
            assert trace[:2] == ["started", "write"]
        else:
            assert trace == ["Back"]
        print("F12/Escape observed:", trace)
        await review(3, "Return", "Return")  # missing helper
        await review(4, "Escape", "Return", "Return")  # new deliberate protected Save
        await review(5, "Return", "F12")  # missing client
        await review(6, "Escape", "Return", "Return")  # old signals + repeat
        await review(7, "Return", "BackSpace", "Return")  # Back during protected Clear
        await review(8, "Return", "F12")  # edit and restore
        for trial in (9, 10, 11):  # focus, watch and keyboard interruption
            await review(trial, "F12")
        await review(12, "F7", "Return")  # ordinary → protected → ordinary
        await review(13, "Return")  # ordinary OK
        await review(14, "F7", "Return", "BackSpace", "Return")  # protected Clear
        await keys("F6", "Return", "F6")
        assert "fixture row clear" in messages() and "fixture editor clear" in messages()
        await review(15, "Return", "Escape")  # Back while missing
        await keys("Return", "Return")
        await marker("ready 16")
        await review(17, "F12")  # independent keyboard Clear, not a held result
        assert "fixture retired 16" in messages()
        saved = ["2"] if "write" in trace else []
        assert re.findall(r"fixture write (\d+)", messages()) == ["1", *saved, "4", "6", "13", "14", "17"]
        assert re.findall(r"fixture replay (\d+)", messages()) == ["4", "6", "6"]
        assert calls() == ["status", "hold", "saved", *(["saved"] * len(saved)),
                           "hold", "saved", "hold", "saved", "hold", "saved", "hold", "cleared",
                           "hold", "cleared"]
        print("Missing launches, stale signals, injected interruptions, protected Save/Clear and ordinary OK passed")
    assert not any(word in messages() for word in ("fixture.invalid", "TypeError", "ReferenceError",
                                                   "Binding loop", "Error: "))


run(check, replies=None)
for outcome in ("success", "lost", "null"):
    run(lambda tv: check(tv, outcome), replies=None)
