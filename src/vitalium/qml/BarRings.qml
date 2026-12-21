import QtQuick
import Ium

// Vitalium's bar piece: processor, memory and, on a laptop, the battery as three small rings.
// The numbers come from the tray icon's reading every two seconds. The rings keep their size on hover; the numbers are in Vitalium's window.
Item {
    id: rings
    objectName: "vitaliumRings"
    readonly property var c: theme.colors
    // A ring as SVG, so it stays sharp at every scale (QtQuick.Shapes and Canvas do not)
    function ring(value, ink) {
        const round = 2 * Math.PI * 8.5
        const part = Math.max(0, Math.min(100, value)) / 100
        return "data:image/svg+xml;utf8," + encodeURIComponent(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            + '<circle cx="12" cy="12" r="8.5" fill="none" stroke="' + ink + '" stroke-opacity="0.28" stroke-width="3.4"/>'
            + (part < 0.01 ? "" : '<circle cx="12" cy="12" r="8.5" fill="none" stroke="' + ink + '" stroke-width="3.4" stroke-linecap="round"'
                + ' stroke-dasharray="' + (round * part).toFixed(2) + " " + round.toFixed(2) + '" transform="rotate(-90 12 12)"/>')
            + "</svg>")
    }

    implicitWidth: row.implicitWidth + 10  // ink 6 px in from either edge, as in the pieces beside it
    height: bar.height

    component Ring: Item {
        property real value: 0
        property string ink: rings.c.accent
        property string name: ""
        objectName: "ring_" + name
        width: 18
        height: rings.height
        Image {
            width: 18; height: 18
            anchors.verticalCenter: parent.verticalCenter
            sourceSize: Qt.size(Math.ceil(18 * Screen.devicePixelRatio), Math.ceil(18 * Screen.devicePixelRatio))
            source: rings.ring(Math.round(parent.value / 2) * 2, parent.ink)  // steps of 2 %: drawn less often
        }
    }

    Row {
        id: row
        x: 5; height: parent.height; spacing: 5
        Ring { name: "cpu"; visible: settings.values.ring_cpu || !settings.values.ring_ram && !settings.values.ring_battery; value: pulse.cpu; ink: rings.c.accent }
        Ring { name: "ram"; visible: settings.values.ring_ram; value: pulse.ram; ink: rings.c.accent2 }
        Ring {
            name: "battery"
            visible: settings.values.ring_battery && pulse.battery >= 0
            value: Math.max(0, pulse.battery)
            ink: pulse.battery < 20 && !pulse.plugged ? rings.c.accent2 : rings.c.accent
        }
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: {
            const p = rings.mapToGlobal(0, 0)
            module.open("show", p.x, p.y, rings.width, rings.height)
        }
    }
}
