"""Smart Home panel with private synthetic keys, fictional cache and inert stdin client."""
import asyncio
import json
import shutil
import subprocess

from visus_wayland import DASHBOARD, run

# Keep the real status timer. Hold the control response independently of the cache.
CLIENT = """#!/bin/sh
[ "$#" = 1 ] || exit 2
case "$1" in
    ha.status) cat cache ;;
    ha.control)
        IFS= read -r line || exit 2
        echo "$line" >> calls
        while [ ! -f answer ]; do sleep .02; done
        cat answer ;;
    *) echo unexpected >> calls; exit 2 ;;
esac
"""

LAMP = dict(name="Lamp", room="Loft", entity_id="light.orbit", state="off",
            available=True, favorite=False, actions=["Toggle"])
PLUG = dict(LAMP, entity_id="switch.orbit", state="on")


def snapshot(*rows, connected=True, url="https://home.invalid"):
    return dict(url=url, connected=connected, message="Fixture", entities=rows)


def prepare(root, replay):
    (root / "light").mkdir()
    for name in ("Panel.qml", "Glyph.qml", "Appearance.qml", "SecretKeyboard.qml",
                 "AddressKeyboard.qml", "SettingsBackdrop.qml", "light/network.jpg"):
        shutil.copyfile(DASHBOARD / name, root / name)
    client = root / "consumer"
    client.write_text(CLIENT)
    client.chmod(0o700)
    source = (DASHBOARD / "SmartHome.qml").read_text()

    def replace(old, new):
        nonlocal source
        assert source.count(old) == 1, old
        source = source.replace(old, new)

    replace('["visusctl", "ha." + action]', f'["{client}", "ha." + action]')
    replace("function key(event) {", """function key(event) {
        if (event.isAutoRepeat && event.key === Qt.Key_Return) console.log("Toggle repeat")
        if (event.key === Qt.Key_F6) { coreOnline = false; return }
        if (event.key === Qt.Key_F7) { coreOnline = true; return }
        if (event.key === Qt.Key_F8) {
            const labels = [toggleId, toggleName, toggleRoom, toggleOutcome]
            const fits = labels.every(t => t.visible && !t.truncated && t.contentWidth <= t.width &&
                t.y + t.height <= toggleResult.height && t.x + t.width <= toggleResult.width)
            console.log("Toggle fit", fits && toggleResult.y >= list.y + list.height &&
                toggleResult.y + toggleResult.height <= footer.y && footer.y + footer.height <= view.height)
            return
        }""")
    replace("call.destroy()", """console.log("HA_VIEW " + [
            call.action, snapshot.message, entries[list.currentIndex - 2]?.entity_id,
            selectedId, footer.text, toggleResult.visible, toggleId.text, toggleName.text,
            toggleRoom.text, toggleOutcome.text
        ].join("|") + "|")
        call.destroy()""")
    if replay:
        # Separate session: retain only the first completed client. Deliver
        # its signals again while the second Toggle owns the panel.
        replace("id: view\n", "id: view\n    property var oldClient: null\n")
        replace("call.destroy()", """if (call.toggle && !oldClient) oldClient = call
        else call.destroy()""")
        replace("sent = true", """sent = true
                if (toggle && view.oldClient) {
                    const old = view.oldClient
                    old.started()
                    old.startup.triggered()
                    view.receive(old, '{"url":"https://other.invalid","entities":[]}')
                    old.exited(0, 0)
                    if (view.client === call && view.toggleReceipt === "Sending…" &&
                            !view.comparisonLost && view.lastToggle.id === "switch.orbit")
                        console.log("Stale signals ignored")
                }""")
    (root / "SmartHome.qml").write_text(source)
    (root / "shell.qml").write_text("""import QtQuick
import Quickshell
ShellRoot {
    FloatingWindow {
        fullscreen: true; visible: true
        SmartHome {
            anchors.fill: parent; focus: true
            coreOnline: true; localKeyRequired: true
            Component.onCompleted: Appearance.textSize = 100
        }
    }
}
""")


async def check(tv, replay=False):
    root = tv.root
    prepare(root, replay)
    tv.start("wtype", "-s", "90000")
    calls = root / "calls"
    answer = root / "answer"
    expected = []

    def log():
        return (root / "log").read_text(errors="replace")

    def views(action):
        return [line.split("HA_VIEW ")[1].split("|")[:-1] for line in log().splitlines()
                if "HA_VIEW " + action + "|" in line and line.count("|") >= 10]

    def count():
        assert [json.loads(line) for line in calls.read_text().splitlines()] == expected

    def write(path, data):
        temp = root / "next"
        temp.write_text(json.dumps(data) + "\n")
        temp.replace(path)

    serial = 0

    async def publish(data, *, start=False):
        nonlocal serial
        serial += 1
        label = "Trial" + str(serial)
        write(root / "cache", dict(data, message=label))
        if start:
            tv.start("qs", "--path", str(root / "shell.qml"))
        await tv.wait_for(lambda: any(v[1] == label for v in views("status")))
        count()
        return next(v for v in views("status") if v[1] == label)

    async def issue(row, *, hold=False):
        answer.unlink(missing_ok=True)
        expected.append(dict(entity_id=row["entity_id"], command="Toggle"))
        await tv.keys("Return")
        if hold:
            proc = await asyncio.create_subprocess_exec(
                "wtype", "-s", "150", "-P", "Return", "-s", "1400", "-p", "Return", "-s", "100", env=tv.env)
            assert await proc.wait() == 0
            assert "Toggle repeat" in log()
        else:
            await tv.keys("Return")
        await tv.wait_for(lambda: len(calls.read_text().splitlines()) >= len(expected))
        count()

    async def reply(data):
        write(answer, data)
        await tv.wait_for(lambda: len(views("control")) == len(expected))
        count()
        return views("control")[-1]

    accepted = "Command accepted"
    unknown = "Result unknown · Check the device"
    lost = "Comparison interrupted"

    def result(view, row, receipt, report):
        assert view[5:] == [
            "true", "Last Toggle   ·   " + row["entity_id"], row["name"], row["room"],
            f"{receipt}    ·    Before: {row['state']}    ·    {report}",
        ], view
        assert "try again" not in view[4].lower()

    async def visible():
        before = log().count("Toggle fit true")
        await tv.keys("F8")
        assert log().count("Toggle fit true") == before + 1
        frame = subprocess.check_output(
            ["grim", "-g", "95,896 1720x94", "-t", "ppm", "-"], env=tv.env)
        _, size, _, pixels = frame.split(b"\n", 3)
        assert size == b"1720 94"
        cut = 46 * 1720 * 3
        for line in (pixels[:cut], pixels[cut:]):
            assert line.count(bytes.fromhex("edf5ff")) > 100, "Missing Toggle result line"

    old = snapshot(LAMP, PLUG)
    changed = snapshot(dict(LAMP, state="on"), PLUG)
    await publish(old, start=True)
    await tv.keys("Down")
    await publish(old)
    await issue(LAMP, hold=not replay)
    await tv.keys("Down")
    receipt = await reply(old)
    assert receipt[2:4] == ["switch.orbit", ""]
    result(receipt, LAMP, accepted, "HA reports: off")
    updated = await publish(changed)
    assert updated[2:4] == ["switch.orbit", ""]
    result(updated, LAMP, accepted, "HA reports: on")
    await visible()
    print("Duplicate labels, moved cursor, stale receipt then delayed light state passed", flush=True)
    await issue(PLUG)
    await tv.keys("Return")
    result(await reply({"error": "Home Assistant request failed"}), PLUG, unknown, "Awaiting report")
    off = dict(PLUG, state="off")
    current = snapshot(LAMP, off)
    result(await publish(current), PLUG, unknown, "HA reports: off")
    if replay:
        assert log().count("Stale signals ignored") == 1
        print("Injected old start, timer, reply and exit ignored; two exact commands", flush=True)
    else:
        result(await publish(snapshot(LAMP, dict(off, name="New lamp"))), PLUG, unknown, lost)
        result(await publish(current), PLUG, unknown, lost)
        await visible()
        await publish(current)
        await issue(off)
        result(await reply(current), off, accepted, "HA reports: off")
        offline = snapshot(*(dict(row, available=False, actions=[]) for row in (LAMP, off)), connected=False)
        result(await publish(offline), off, accepted, lost)
        result(await publish(current), off, accepted, lost)
        print("Unknown, rename and HA offline stayed distinct through same-label return", flush=True)

        await issue(off)
        await tv.keys("F6", "F7")  # Core loss while the issued action is outstanding.
        result(await reply(changed), off, unknown, lost)
        result(await publish(current), off, unknown, lost)
        await issue(off)
        result(await reply(changed), off, accepted, "HA reports: on")
        result(await publish(snapshot(LAMP, dict(PLUG, room="Hall"))), off, accepted, lost)
        result(await publish(changed), off, accepted, lost)
        assert len(expected) == 5
        print("Core loss, late reply, fresh action and room change passed; held OK, five exact commands", flush=True)
    count()
    assert not any(word in log() for word in ("TypeError", "ReferenceError", "Binding loop", "Error: "))


run(check, replies=None)
run(lambda tv: check(tv, replay=True), replies=None)
