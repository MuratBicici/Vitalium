import QtQuick
import Ium

Item {
    id: root
    readonly property var t: i18n.t
    readonly property var c: theme.colors
    readonly property var n: monitor.now
    property bool fromBottom: true               // the card grows from the taskbar
    property string panel: ""                    // "" or "settings"
    property bool active: false
    property real shown: 0
    property real arrival: 0

    function faded(hex, a) { const q = Qt.color(hex); return Qt.rgba(q.r, q.g, q.b, a) }
    function late(i) { const k = Math.max(0, Math.min(1, (arrival - i * 0.06) / 0.6)); return Math.pow(1 - k, 3) }

    // --- called by the window ---
    function prepare() { closing.stop(); shown = 0; arrival = 0; panel = ""; active = true; scroll.contentY = 0; forceActiveFocus(); opening.restart() }
    function dismiss() { if (!active) return; active = false; opening.stop(); closing.restart() }
    function focusLost() { if (active && shown > 0.5) dismiss() }

    ParallelAnimation {
        id: opening
        NumberAnimation { target: root; property: "shown"; to: 1; duration: 420; easing.type: Easing.OutQuint }
        NumberAnimation { target: root; property: "arrival"; from: 0; to: 1; duration: 760 }
    }
    SequentialAnimation {
        id: closing
        NumberAnimation { target: root; property: "shown"; to: 0; duration: 180; easing.type: Easing.InCubic }
        ScriptAction { script: monitor.close() }
    }

    component Box: Rectangle {
        property real turn: 0
        radius: 20; color: root.faded(root.c.surface, 0.85); clip: true
        opacity: 1 - root.late(turn); transform: Translate { y: root.late(turn) * 24 * (root.fromBottom ? 1 : -1) }
    }
    component Small: Label { font.pixelSize: 12; color: root.c.muted }
    component Big: Label { font { pixelSize: 26; weight: Font.Bold } }

    MouseArea { anchors.fill: parent; onClicked: root.dismiss() }
    Rectangle {
        id: card
        objectName: "card"
        readonly property real wanted: (root.panel ? options.wanted : body.height) + 32
        width: root.width - 24; height: Math.min(root.height - 20, wanted)
        Behavior on height { enabled: root.arrival === 1; NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
        x: 12; y: root.fromBottom ? root.height - height - 8 + (1 - root.shown) * 30 : 8 - (1 - root.shown) * 30
        opacity: Math.min(1, root.shown * 1.4); scale: 0.93 + 0.07 * root.shown; transformOrigin: root.fromBottom ? Item.Bottom : Item.Top
        radius: 26; border { width: 1; color: root.c.border }
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.tint(root.c.base, root.faded(root.c.accent, theme.light ? 0.035 : 0.12)) }
            GradientStop { position: 0.5; color: root.c.base }
        }
        MouseArea { anchors.fill: parent; onClicked: root.forceActiveFocus() }

        // --- NUMBERS ---
        Edges { flick: scroll }
        Flickable {
            id: scroll
            anchors { fill: parent; margins: 16 }
            contentHeight: body.height; clip: contentHeight > height + 1; boundsBehavior: Flickable.StopAtBounds; acceptedButtons: Qt.NoButton
            opacity: root.panel ? 0 : 1; visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 160 } }
            Column {
                id: body
                width: scroll.width; spacing: 8

                Item {
                    width: parent.width; height: 34; opacity: 1 - root.late(0)
                    Label { x: 4; anchors.verticalCenter: parent.verticalCenter; text: root.t.title; font { pixelSize: 21; weight: Font.Bold } }
                    Small { anchors { right: gear.left; rightMargin: 12; verticalCenter: parent.verticalCenter } text: root.n.uptime }
                    Pill { id: gear; objectName: "settingsButton"; icon: "settings"; implicitHeight: 32; anchors { right: parent.right; verticalCenter: parent.verticalCenter } onClicked: root.panel = "settings" }
                }

                Row {
                    spacing: 8
                    Repeater {
                        model: ["cpu", "ram"]
                        Box {
                            id: main
                            required property string modelData
                            required property int index
                            readonly property color ink: index ? root.c.accent2 : root.c.accent
                            turn: 0.6 + index * 0.5; width: (body.width - 8) / 2; height: 118
                            Small { x: 15; y: 11; text: root.t[main.modelData] }
                            Small { anchors { right: parent.right; rightMargin: 15 } y: 11; visible: main.index === 1; text: root.n.ramOf; font.pixelSize: 11 }
                            Big { x: 15; y: 26; text: root.n[main.modelData + "Text"]; color: main.ink }
                            Graph { box: main; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 52; points: root.n[main.modelData + "G"]; color: main.ink; count: root.n.count; running: root.active }
                        }
                    }
                }

                Box {   // battery
                    id: pack
                    objectName: "battery"
                    readonly property var b: root.n.battery || ({ percent: 0, percentText: "", state: "", watts: "", health: 0, healthText: "", capacity: "", cycles: "", charging: false, plugged: false, low: false })
                    readonly property color ink: b.low ? root.c.accent2 : root.c.accent
                    visible: !!root.n.battery; turn: 1.3; width: body.width; height: b.health ? 124 : 84
                    Graph { box: pack; anchors { right: parent.right; top: parent.top; topMargin: 34 } width: parent.width * 0.42; height: 44; visible: pack.b.watts !== ""; opacity: 0.8; peak: 0; points: root.n.wattsG; color: root.c.accent2; count: root.n.count; running: root.active }
                    Small { x: 15; y: 11; text: root.t.battery + "  ·  " + pack.b.state }
                    Small { anchors { right: parent.right; rightMargin: 15 } y: 11; visible: pack.b.watts !== ""; text: (pack.b.charging ? root.t.charge_power : root.t.draw) + "  " + pack.b.watts; color: root.c.text }
                    // The battery fills up from the left
                    Rectangle {
                        id: cell
                        x: 15; y: 38; width: 58; height: 28; radius: 9; color: root.c.hover
                        Rectangle { x: 3; y: 3; height: 22; radius: 6; color: pack.ink; width: Math.max(8, 52 * pack.b.percent / 100); Behavior on width { NumberAnimation { duration: 600; easing.type: Easing.OutCubic } } }
                        Rectangle { anchors { left: parent.right; leftMargin: 2; verticalCenter: parent.verticalCenter } width: 3; height: 11; radius: 1.5; color: root.c.hover }
                        Icon { anchors.centerIn: parent; visible: pack.b.charging || pack.b.plugged; name: pack.b.charging ? "bolt" : "plug"; filled: pack.b.charging; size: 17; color: pack.b.percent > 55 ? root.c.base : root.c.text }
                        SequentialAnimation on opacity {
                            running: pack.b.charging && root.active; loops: Animation.Infinite; alwaysRunToEnd: true
                            NumberAnimation { to: 0.72; duration: 1100; easing.type: Easing.InOutSine }
                            NumberAnimation { to: 1; duration: 1100; easing.type: Easing.InOutSine }
                        }
                    }
                    Big { x: 88; y: 34; text: pack.b.percentText; color: pack.ink }
                    Item {
                        visible: pack.b.health > 0; x: 15; y: 84; width: parent.width - 30; height: 30
                        Small { text: root.t.health + "  " + pack.b.healthText; color: root.c.text }
                        Small { anchors.right: parent.right; font.pixelSize: 11; text: [pack.b.capacity, pack.b.cycles].filter(x => x).join("  ·  ") }
                        Bar { y: 21; width: parent.width; height: 5; share: pack.b.health; ink: pack.b.health < 70 ? root.c.accent2 : root.c.accent }
                    }
                }

                Box {   // cores
                    turn: 1.8; width: body.width; height: 72
                    Small { x: 15; y: 9; text: root.t.cores }
                    Small { anchors { right: parent.right; rightMargin: 15 } y: 9; text: root.n.cores.length || ""; font.pixelSize: 11 }
                    Row {
                        id: cores
                        x: 15; y: 32; width: parent.width - 30; height: 28
                        readonly property int many: Math.max(1, root.n.cores.length)
                        spacing: many > 32 ? 2 : 4
                        Repeater {
                            model: root.n.cores.length
                            Rectangle {
                                id: core
                                required property int index
                                readonly property real load: root.n.cores[index] || 0
                                width: (cores.width - (cores.many - 1) * cores.spacing) / cores.many; height: 28; radius: Math.min(4, width / 2); color: root.c.hover
                                Rectangle {
                                    anchors.bottom: parent.bottom
                                    width: parent.width; radius: parent.radius; height: Math.max(3, 28 * core.load / 100)
                                    color: Qt.tint(root.c.accent, root.faded(root.c.accent2, Math.max(0, core.load - 40) / 60))
                                    Behavior on height { NumberAnimation { duration: 450; easing.type: Easing.OutCubic } }
                                }
                            }
                        }
                    }
                }

                Box {   // graphics card
                    id: graphics
                    objectName: "graphics"
                    readonly property var g: root.n.gpu || ({ name: "", load: "", memory: 0, memoryText: "", heat: "", hot: false })
                    visible: !!root.n.gpu || root.n.gpuAsleep; turn: 2.3; width: body.width; height: root.n.gpuAsleep ? 60 : 92
                    Behavior on height { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                    Item {
                        anchors.fill: parent; visible: !root.n.gpuAsleep
                        Graph { box: graphics; anchors { right: parent.right; bottom: parent.bottom; top: parent.top; topMargin: 34 } width: parent.width * 0.5; points: root.n.gpuG; color: root.c.accent; opacity: 0.8; count: root.n.count; running: root.active }
                        Small { x: 15; y: 11; width: parent.width - heat.width - 40; elide: Text.ElideRight; text: root.t.gpu + (graphics.g.name ? "  ·  " + graphics.g.name : "") }
                        Small { id: heat; anchors { right: parent.right; rightMargin: 15 } y: 11; text: graphics.g.heat; color: graphics.g.hot ? root.c.accent2 : root.c.text }
                        Big { x: 15; y: 28; text: graphics.g.load; color: root.c.accent }
                        Small { x: 92; y: 41; text: graphics.g.memoryText; font.pixelSize: 11 }
                        Bar { x: 15; y: 70; width: parent.width * 0.46; share: graphics.g.memory; ink: root.c.accent2 }
                    }
                    Item {
                        anchors.fill: parent; visible: root.n.gpuAsleep
                        Small { x: 15; y: 12; text: root.t.gpu; color: root.c.text }
                        Small { x: 15; y: 31; width: wake.x - 25; elide: Text.ElideRight; text: root.t.gpu_asleep; font.pixelSize: 11 }
                        Pill { id: wake; objectName: "wakeGpu"; implicitHeight: 32; anchors { right: parent.right; rightMargin: 13; verticalCenter: parent.verticalCenter } text: root.t.gpu_show; onClicked: monitor.wakeGpu() }
                    }
                }

                Row {   // disk and network
                    spacing: 8
                    Box {
                        id: disk
                        turn: 2.9; width: (body.width - 8) / 2; height: Math.max(100, disks.height + 60)
                        Small { x: 15; y: 11; text: root.t.disk }
                        Column {
                            id: disks
                            x: 15; y: 31; width: parent.width - 30; spacing: 7
                            Repeater {
                                model: root.n.disks.length
                                Item {
                                    id: one
                                    required property int index
                                    readonly property var d: root.n.disks[index] || ({ name: "", share: 0, text: "" })
                                    width: disks.width; height: 23
                                    Small { text: one.d.name; color: root.c.text }
                                    Small { anchors.right: parent.right; text: one.d.text; font.pixelSize: 11 }
                                    Bar { y: 18; width: parent.width; height: 5; share: one.d.share; ink: one.d.share > 90 ? root.c.accent2 : root.c.accent }
                                }
                            }
                        }
                        Small { x: 15; anchors { bottom: parent.bottom; bottomMargin: 9 } width: parent.width - 30; elide: Text.ElideRight; visible: root.n.read !== ""; text: root.t.read + " " + root.n.read + "   " + root.t.write + " " + root.n.write; font.pixelSize: 10 }
                    }
                    Box {
                        id: net
                        turn: 3.3; width: (body.width - 8) / 2; height: disk.height
                        Graph { box: net; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 40; points: root.n.netG; color: root.c.accent2; peak: 0; opacity: 0.75; count: root.n.count; running: root.active }
                        Small { x: 15; y: 11; text: root.t.network }
                        Icon { x: 14; y: 31; name: "down"; size: 15; color: root.c.accent2 }
                        Label { x: 35; y: 29; text: root.n.down }
                        Icon { x: 14; y: 52; name: "up"; size: 15; color: root.c.muted }
                        Small { x: 35; y: 51; text: root.n.up }
                    }
                }

                Item {
                    width: parent.width; height: 38; opacity: 1 - root.late(3.8)
                    Label { x: 4; anchors.verticalCenter: parent.verticalCenter; text: root.t.top }
                    Rectangle {
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        width: 176; height: 30; radius: 15; color: root.c.surface
                        Rectangle { x: monitor.byRam ? 88 : 0; width: 88; height: 30; radius: 15; color: root.c.accent; Behavior on x { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } } }
                        Repeater {
                            model: ["cpu", "ram"]
                            Label {
                                id: choice
                                required property string modelData
                                required property int index
                                objectName: "sort_" + modelData
                                x: index * 88; width: 88; height: 30; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                text: root.t[modelData]; font.pixelSize: 12; color: (index === 1) === monitor.byRam ? root.c.base : root.c.muted
                                Behavior on color { ColorAnimation { duration: 200 } }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: monitor.sortByRam(choice.index === 1) }
                            }
                        }
                    }
                }

                ListView {
                    id: list
                    objectName: "list"
                    width: parent.width; height: 6 * 46 - 4; spacing: 4; interactive: false; clip: true
                    opacity: 1 - root.late(4.2)
                    model: monitor.programs
                    delegate: ProgramRow { width: list.width }
                    add: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 220 } }
                    remove: Transition { NumberAnimation { properties: "opacity,scale"; to: 0; duration: 200; easing.type: Easing.InCubic } }
                    displaced: Transition { NumberAnimation { property: "y"; duration: 320; easing.type: Easing.OutCubic } NumberAnimation { properties: "opacity,scale"; to: 1; duration: 160 } }
                    move: Transition { NumberAnimation { property: "y"; duration: 320; easing.type: Easing.OutCubic } NumberAnimation { properties: "opacity,scale"; to: 1; duration: 160 } }
                }
            }
        }

        // --- SETTINGS ---
        SettingsPage {
            id: options
            objectName: "settingsPage"
            x: 16; y: 16; width: parent.width - 32; height: parent.height - 32; settingsCorner: 20
            opacity: root.panel ? 1 : 0; visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 200 } }
            onBack: { root.panel = ""; root.forceActiveFocus() }
            SettingsGroup {
                title: system.hosted ? root.t.rings : root.t.tray_settings
                SettingSwitch { key: "live_icon"; visible: !system.hosted; text: root.t.live_icon; hint: root.t.live_icon_hint }  // inside a host there is no tray icon of Vitalium's own
                SettingSwitch { key: "ring_cpu"; visible: system.hosted; text: root.t.cpu }
                SettingSwitch { key: "ring_ram"; visible: system.hosted; text: root.t.ram }
                SettingSwitch { key: "ring_battery"; visible: system.hosted; text: root.t.battery }
            }
            SettingsGroup {
                title: root.t.gpu_settings
                SettingSwitch { key: "gpu_on_battery"; text: root.t.gpu_on_battery; hint: root.t.gpu_on_battery_hint }
            }
        }
    }
    focus: true
    Keys.onEscapePressed: { if (panel) { panel = ""; forceActiveFocus() } else dismiss() }
}
