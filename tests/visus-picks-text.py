"""Render maximum-size external Picks in an isolated Quickshell session."""
import shutil

from visus_wayland import DASHBOARD, run


async def check(tv):
    for name in ("Picks", "Current", "Appearance", "Glyph"):
        shutil.copy(DASHBOARD / (name + ".qml"), tv.root)
    shell = tv.root / "shell.qml"
    shell.write_text("""
import QtQuick
import Quickshell

ShellRoot {
    PanelWindow {
        anchors { left: true; top: true; right: true; bottom: true }
        Picks {
            id: picks
            width: 1920; height: 1080
            property bool spaced: false
            overlay: ({components: [{kind: "recommendation", id: "pick0",
                text: spaced ? ("W".repeat(17) + " ").repeat(6).trim() : "W".repeat(120),
                detail: "M".repeat(100),
                reason: spaced ? ("W".repeat(21) + " ").repeat(9).trim()
                               : "<b>" + "W".repeat(193) + "</b>"}]})
            Component.onCompleted: {
                Appearance.animations = false
                Appearance.textSize = 100
                choose(0)
            }
        }
        Timer {
            interval: 180; repeat: true; running: true
            function inspect(item) {
                if (item.children.length === 3 && item.children[0].text === picks.cards[0].text
                        && item.children[1].text === "M".repeat(100)) {
                    const [title, detail, reason] = item.children
                    for (const label of [title, detail, reason]) {
                        if (label.truncated || label.contentWidth > label.width + 1 ||
                                label.contentHeight > label.height + 1 || label.textFormat !== Text.PlainText)
                            throw Error("Clipped detail: " + label.text.length)
                    }
                    if (item.parent.height > 1000 || reason.y + reason.height + item.y > item.parent.height - 110)
                        throw Error("Details overlap the return hint")
                    return true
                }
                return item.children.some(child => inspect(child))
            }
            onTriggered: {
                if (!picks.details || !inspect(picks)) return
                console.log("fits", Appearance.textSize, picks.spaced)
                if (Appearance.textSize !== 80) Appearance.textSize -= 10
                else if (picks.spaced) stop()
                else {
                    Appearance.textSize = 100
                    picks.spaced = true
                    picks.choose(0)
                }
            }
        }
    }
}
""")
    tv.start("qs", "--path", str(shell))
    def rendered():
        output = (tv.root / "log").read_text()
        assert "Clipped detail" not in output and "Details overlap" not in output
        assert "Binding loop" not in output
        return all(f"fits {size} {spaced}" in output
                   for size in (100, 90, 80) for spaced in ("false", "true"))

    await tv.wait_for(rendered)
    print("Maximum film details fit at 100%, 90% and 80% with plain-text markup")


run(check, replies=None)
