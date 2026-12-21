import QtQuick
import Ium

// One program. Holding it down fills the row and then closes the program
Rectangle {
    id: row
    required property var model
    property real fill: 0
    readonly property var t: i18n.t
    readonly property var c: theme.colors
    readonly property bool held: fill > 0.02
    readonly property string under: held ? "" : model.note ? t[model.note] : mouse.containsMouse ? (model.closable ? t.hold_to_close : t.windows_part) : ""
    readonly property bool wide: under.length > 24
    height: 42; radius: 14; clip: true
    function faded(hex, a) { const q = Qt.color(hex); return Qt.rgba(q.r, q.g, q.b, a) }
    color: mouse.containsMouse ? c.hover : faded(c.surface, 0.85)
    Behavior on color { ColorAnimation { duration: 140 } }
    Rectangle {
        visible: !row.held; height: parent.height; radius: 14
        color: row.faded(monitor.byRam ? row.c.accent2 : row.c.accent, 0.16)
        width: Math.max(28, parent.width * row.model.share)
        Behavior on width { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }
    }
    Rectangle { height: parent.height; radius: 14; width: Math.max(28, parent.width * row.fill); opacity: Math.min(1, row.fill * 6); color: row.c.accent2 }
    Image { id: icon; x: 12; anchors.verticalCenter: parent.verticalCenter; width: 22; height: 22; source: row.model.icon; mipmap: true; opacity: row.model.busy ? 0.4 : 1 }
    Icon { anchors.centerIn: icon; visible: icon.status !== Image.Ready; name: "app"; size: 19; color: row.c.muted }
    Column {
        anchors.verticalCenter: parent.verticalCenter
        x: 46; width: (row.wide ? row.width - 14 : numbers.x - 8) - x
        Label { width: parent.width; elide: Text.ElideRight; font.pixelSize: 13; visible: !row.wide; text: row.model.name + (row.model.count > 1 ? "  ×" + row.model.count : ""); color: row.fill > 0.35 ? row.c.base : row.c.text }
        Label { width: parent.width; elide: Text.ElideRight; visible: text !== ""; text: row.under; font { pixelSize: 11; weight: Font.Normal } color: row.model.note && !row.model.busy ? row.c.accent2 : row.c.muted }
    }
    Item {
        id: numbers
        x: parent.width - 136; width: 124; height: parent.height; visible: !row.wide
        Label { width: 52; height: parent.height; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter; font.pixelSize: 13; text: row.model.cpu; color: row.fill > 0.75 ? row.c.base : monitor.byRam ? row.c.muted : row.c.accent }
        Label { x: 56; width: 68; height: parent.height; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter; font.pixelSize: 13; text: row.model.ram; color: row.fill > 0.9 ? row.c.base : monitor.byRam ? row.c.accent2 : row.c.muted }
    }
    NumberAnimation { id: filling; target: row; property: "fill"; to: 1; duration: 900; easing.type: Easing.InOutSine; onFinished: { monitor.closeProgram(row.model.id); emptying.restart() } }
    NumberAnimation { id: emptying; target: row; property: "fill"; to: 0; duration: 320; easing.type: Easing.OutCubic }
    function letGo() { monitor.hold(false); if (filling.running) { filling.stop(); emptying.restart() } }
    MouseArea {
        id: mouse
        anchors.fill: parent; hoverEnabled: true; cursorShape: row.model.closable ? Qt.PointingHandCursor : Qt.ArrowCursor
        onPressed: if (row.model.closable && !row.model.busy) { monitor.hold(true); emptying.stop(); filling.restart() }
        onReleased: row.letGo()
        onCanceled: row.letGo()
        onContainsMouseChanged: if (!containsMouse) row.letGo()
    }
}
