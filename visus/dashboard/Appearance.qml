pragma Singleton
import QtQuick

QtObject {
    readonly property color ice: "#bfeaff"
    readonly property int focusDuration: 135
    property string homeLayout: "classic"
    property int textSize: 90
    function px(size) {
        return Math.max(20, Math.round(size * textSize / 100))
    }
    property bool animations: true
    property int timeout: 0
    property int saver: 3
    property string wallpaper: "aurora"
    function apply(settings) {
        homeLayout = settings.homeLayout ?? "classic"
        textSize = settings.textSize ?? 90
        animations = settings.animations
        timeout = settings.timeout
        saver = settings.saver ?? 3
        wallpaper = settings.wallpaper
    }
}
