import QtQuick

// Draw once at dashboard resolution. Only the texture moves on focus changes.
Item {
    id: current
    property int step: 0
    property bool drift: false
    clip: true
    Canvas {
        width: 2180; height: 820
        x: -220 + (current.step % 6) * 38
        y: (parent.height - height) / 2
        Behavior on x {
            enabled: Appearance.animations
            NumberAnimation { duration: 540; easing.type: Easing.OutQuint }
        }
        transform: Translate {
            SequentialAnimation on y {
                running: current.visible && current.drift && Appearance.animations
                loops: Animation.Infinite
                NumberAnimation { from: -36; to: 36; duration: 7500; easing.type: Easing.InOutSine }
                NumberAnimation { to: -36; duration: 7500; easing.type: Easing.InOutSine }
            }
        }
        onPaint: {
            const ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            const glow = ctx.createRadialGradient(1490, 405, 0, 1490, 405, 403)
            glow.addColorStop(0, "#183a42")
            glow.addColorStop(1, "transparent")
            ctx.fillStyle = glow
            ctx.fillRect(0, 0, width, height)
            const ink = ctx.createLinearGradient(420, 0, 2160, 0)
            ink.addColorStop(0, "transparent")
            ink.addColorStop(.28, "#24546c")
            ink.addColorStop(.54, "#8277ff")
            ink.addColorStop(.76, "#75ffda")
            ink.addColorStop(1, "#208aab")
            ctx.strokeStyle = ink
            for (let i = 0; i < 96; i++) {
                const t = i / 95
                ctx.globalAlpha = .23 + .66 * Math.pow(t, 4)
                ctx.lineWidth = 1.5
                ctx.beginPath()
                ctx.moveTo(420, 490 + 90*t)
                ctx.bezierCurveTo(900, 90 + 800*t, 1310, 724 - 410*t, 1570, 352 + 210*t)
                ctx.bezierCurveTo(1830, -20 + 830*t, 1940, 730 - 520*t, 2180, 290)
                ctx.stroke()
            }
            ctx.globalAlpha = 1
        }
    }
}
