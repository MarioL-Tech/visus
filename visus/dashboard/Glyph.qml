import QtQuick
import QtQuick.Shapes

// All symbols use the same 24-unit stroke grid.
Item {
    id: icon
    required property string name
    property color tint: "white"
    height: width
    readonly property var paths: ({
        spark: "M10 4 Q10 13 2 13 Q10 13 10 22 Q10 13 18 13 Q10 13 10 4 Z M19 2 V8 M16 5 H22",
        happy: "M22 12 A10 10 0 1 1 2 12 A10 10 0 1 1 22 12 M9 9 V10 M15 9 V10 M7 14 Q12 21 17 14",
        browser: "M22 12 A10 10 0 1 1 2 12 A10 10 0 1 1 22 12 M2 12 H22 M12 2 C6 7 6 17 12 22 C18 17 18 7 12 2",
        pause: "M8 5 V19 M16 5 V19",
        previous: "M5 5 V19 M19 5 L8 12 L19 19 Z",
        next: "M19 5 V19 M5 5 L16 12 L5 19 Z",
        search: "M17 10 A7 7 0 1 1 3 10 A7 7 0 1 1 17 10 M15 15 L22 22",
        stop: "M5 5 H19 V19 H5 Z",
        close: "M5 5 L19 19 M19 5 L5 19",
        forward: "M3 5 L12 12 L3 19 Z M12 5 L21 12 L12 19 Z",
        rewind: "M21 5 L12 12 L21 19 Z M12 5 L3 12 L12 19 Z",
        input: "M9 4 H21 V20 H9 M2 12 H15 M10 7 L15 12 L10 17",
        waves: "M5 9 Q12 6 19 10 M6 13 Q12 10 18 14 M7 17 Q12 14 17 17",
        smile: "M2 19 Q11 25 22 17 M18 17 L22 17 L21 21",
        arc: "M2 6 Q12 -2 22 7",
        display: "M2 3 H22 V17 H2 Z M12 17 V21 M7 21 H17",
        system: "M12 2 A10 10 0 1 1 11.99 2 M12 7 V8 M12 11 V17",
        remote: "M6 2 H18 V22 H6 Z M11 19 H13 M10 8 H14 M12 6 V10",
        cec: "M2 8 H22 V13 L18 17 H6 L2 13 Z M7 12 H17",
        home: "M2 11 L12 2 L22 11 M5 9 V21 H10 V15 H14 V21 H19 V9",
        smart: "M9 16 C9 13 5 13 5 9 A7 7 0 1 1 19 9 C19 13 15 13 15 16 Z M9 19 H15 M11 22 H13",
        Videos: "M4 3 H20 Q22 3 22 5 V16 Q22 18 20 18 H4 Q2 18 2 16 V5 Q2 3 4 3 M8 22 H16 M10 7 L15 10.5 L10 14 Z",
        Music: "M3 15 V11 A9 9 0 0 1 21 11 V15 M7 12 H5 Q3 12 3 14 V18 Q3 21 7 21 Z M17 12 H19 Q21 12 21 14 V18 Q21 21 17 21 Z",
        apps: "M3 3 H10 V10 H3 Z M14 3 H21 V10 H14 Z M3 14 H10 V21 H3 Z M14 14 H21 V21 H14 Z",
        settings: "M3 6 H8 M14 6 H21 M3 18 H12 M18 18 H21 M8 6 A3 3 0 1 0 14 6 A3 3 0 1 0 8 6 M12 18 A3 3 0 1 0 18 18 A3 3 0 1 0 12 18",
        network: "M2 8 Q12 -1 22 8 M5 12 Q12 5 19 12 M8 16 Q12 12 16 16 M12 20 H12.1",
        bluetooth: "M5 6 L17 17 L11 22 V2 L17 7 L5 18",
        jellyfin: "M3 19 Q1 18 10 3 Q12 0 14 3 Q23 18 21 19 Q12 22 3 19 Z M9 15 L12 10 L15 15 Z",
        mute: "M3 9 H7 L12 4 V20 L7 15 H3 Z M16 9 Q19 12 16 15 M19 5 Q25 12 19 19",
        muted: "M3 9 H7 L12 4 V20 L7 15 H3 Z M16 9 L22 15 M22 9 L16 15",
        power: "M12 2 V11 M6.5 5.5 A9 9 0 1 0 17.5 5.5",
        back: "M21 12 H3 M11 4 L3 12 L11 20",
        reboot: "M3 4 V10 H9 M3 10 A9 9 0 1 1 5 18",
        up: "M4 12 H20 M12 4 V20",
        down: "M4 12 H20",
        play: "M6 3 L21 12 L6 21 Z",
        note: "M9 17 V5 L20 3 V15 M9 17 A3.5 3 0 1 1 2 17 A3.5 3 0 1 1 9 17 M20 15 A3.5 3 0 1 1 13 15 A3.5 3 0 1 1 20 15",
        film: "M3 3 H21 V21 H3 Z M7 3 V21 M17 3 V21 M3 9 H7 M3 15 H7 M17 9 H21 M17 15 H21 M7 12 H17",
        radio: "M2 12 H4 L6 6 L9 19 L12 3 L15 21 L18 9 L20 12 H22",
        auto: "M3 9 V3 H9 M15 3 H21 V9 M3 15 V21 H9 M15 21 H21 V15"
    })
    Shape {
        width: 24; height: 24
        transformOrigin: Item.TopLeft
        scale: icon.width / 24
        ShapePath {
            strokeColor: icon.tint
            strokeWidth: 1.8
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: icon.paths[icon.name] ?? icon.paths.Videos }
        }
    }
}
