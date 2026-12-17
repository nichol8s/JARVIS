import QtQuick

Item {
    id: orb
    signal triggered()
    property string phase: "dormant"
    property color accent: "#64dce6"
    property color secondary: "#416ef8"
    property color halo: "#9572de"
    property bool minimal: false
    property bool overdrive: false
    property bool observing: false
    property bool contextAvailable: false
    property bool offline: false
    property real level: 0.0
    property real motion: 1.0
    property real t: 0.0

    readonly property color effectiveAccent: {
        if (phase === "error") return "#f36c7e"
        if (phase === "awaiting") return "#ffbc66"
        if (offline || phase === "offline") return "#7c8598"
        if (phase === "researching") return halo
        if (phase === "success") return "#55dfac"
        return accent
    }

    Behavior on accent { ColorAnimation { duration: 280 } }
    Behavior on secondary { ColorAnimation { duration: 280 } }
    Behavior on level { NumberAnimation { duration: 95 } }

    NumberAnimation on t {
        from: 0; to: Math.PI * 2
        duration: phase === "thinking" || phase === "researching" ? 3200 : (phase === "executing" ? 2400 : 7200)
        loops: Animation.Infinite
        running: motion > 0 && visible && (phase !== "dormant" || contextAvailable)
    }

    Item {
        id: core
        anchors.centerIn: parent
        readonly property real ampScale: phase === "listening" || phase === "speaking" ? (1.0 + level * 0.22) : 1.0
        readonly property real breath: motion > 0 && phase !== "dormant" ? (1.0 + 0.04 * Math.sin(t)) : 1.0
        width: orb.minimal ? 18 : 40
        height: width
        scale: (mouse.pressed ? 0.90 : mouse.containsMouse ? 1.08 : 1.0) * ampScale * breath
        Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }

        // Soft optical obsidian housing (zero harsh outer ring)
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: "#e6111622"

            // Context-assistance-available or awaiting indicator dot on outer rim
            Rectangle {
                visible: orb.contextAvailable || orb.observing || orb.phase === "awaiting"
                width: 6; height: 6; radius: 3
                anchors.top: parent.top; anchors.right: parent.right
                anchors.topMargin: 2; anchors.rightMargin: 2
                color: orb.phase === "awaiting" ? "#ffbc66" : orb.effectiveAccent
                opacity: 0.92
            }

            // Inner aurora energy pool
            Rectangle {
                anchors.centerIn: parent
                width: parent.width * 0.78
                height: width
                radius: width / 2
                rotation: orb.motion * (orb.phase === "thinking" || orb.phase === "researching" ? orb.t * 57.3 : 0)
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Qt.alpha(orb.effectiveAccent, 0.80) }
                    GradientStop { position: 0.65; color: Qt.alpha(orb.secondary, 0.42) }
                    GradientStop { position: 1.0; color: "transparent" }
                }
            }

            // Executing / speaking directional pulse core
            Rectangle {
                anchors.centerIn: parent
                width: parent.width * (orb.phase === "executing" ? 0.38 : 0.30)
                height: width
                radius: width / 2
                color: Qt.lighter(orb.effectiveAccent, 1.48)
                opacity: orb.offline ? 0.45 : (0.76 + 0.22 * orb.level)
            }
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        property point origin
        property bool dragging: false
        onPressed: m => { origin = Qt.point(m.x, m.y); dragging = false }
        onPositionChanged: m => {
            if (!pressed) return
            if (Math.abs(m.x - origin.x) + Math.abs(m.y - origin.y) > 4) dragging = true
            if (dragging) {
                Window.window.x += m.x - origin.x
                Window.window.y += m.y - origin.y
            }
        }
        onReleased: {
            if (!dragging) orb.triggered()
            else {
                let w = Window.window, s = w.screen
                w.x = s.virtualX + (w.x - s.virtualX < s.width / 2 ? 12 : s.width - w.width - 12)
            }
        }
    }
}
