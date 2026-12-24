import QtQuick
import QtQuick.Effects

// Drawn once a second. In between only the picture slides, at the speed of the screen
Item {
    id: graph
    property var points: []
    property color color: "white"
    property real peak: 100                      // 0: as high as the highest point
    property int count: 0
    property bool running: true
    required property Rectangle box              // the box it lies in: nothing is drawn outside its round corners
    readonly property real step: width / 29
    onColorChanged: canvas.requestPaint()
    onCountChanged: if (running) { canvas.requestPaint(); slide.restart() }
    Item {
        id: strip
        anchors.fill: parent; clip: true; visible: false; layer.enabled: true
        Canvas {
            id: canvas
            readonly property real sharp: Screen.devicePixelRatio
            width: (graph.width + graph.step) * sharp; height: graph.height * sharp
            scale: 1 / sharp; transformOrigin: Item.TopLeft
            onWidthChanged: requestPaint()
            NumberAnimation { id: slide; target: canvas; property: "x"; from: 0; to: -graph.step; duration: 1000 }
            onPaint: {
                const c = getContext("2d"), v = graph.points, n = v.length, h = graph.height, w = graph.width + graph.step
                c.reset()
                if (!n) return
                c.scale(sharp, sharp)
                const t = graph.peak || Math.max(1, ...v) * 1.15, y = a => h - 2 - Math.min(1, a / t) * (h - 5)
                let x = w - (n - 1) * graph.step
                c.beginPath(); c.moveTo(x, y(v[0]))
                for (let i = 1; i < n; i++) {
                    const a = y(v[i - 1]), b = y(v[i])
                    c.bezierCurveTo(x + graph.step / 2, a, x + graph.step / 2, b, x + graph.step, b); x += graph.step
                }
                c.strokeStyle = graph.color; c.lineWidth = 2; c.lineJoin = "round"; c.stroke()
                c.lineTo(w, h); c.lineTo(w - (n - 1) * graph.step, h); c.closePath()
                const q = graph.color, g = c.createLinearGradient(0, 0, 0, h)
                g.addColorStop(0, Qt.rgba(q.r, q.g, q.b, 0.34)); g.addColorStop(1, Qt.rgba(q.r, q.g, q.b, 0.03)); c.fillStyle = g; c.fill()
            }
        }
    }
    Item {
        id: shape
        anchors.fill: parent; visible: false; layer.enabled: true
        Rectangle { x: -graph.x; y: -graph.y; width: graph.box.width; height: graph.box.height; radius: graph.box.radius }
    }
    MultiEffect { anchors.fill: parent; source: strip; maskEnabled: true; maskSource: shape; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
}
