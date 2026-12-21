import QtQuick

Rectangle {
    id: bar
    property real share: 0                       // 0 to 100
    property color ink: theme.colors.accent
    height: 6; radius: height / 2; color: theme.colors.hover
    Rectangle {
        height: parent.height; radius: parent.radius; color: bar.ink
        width: Math.max(height, parent.width * Math.min(100, bar.share) / 100)
        Behavior on width { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }
    }
}
