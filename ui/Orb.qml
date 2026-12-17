import QtQuick

Item {
    id: orb
    signal triggered()
    property color accent: "#64dce6"
    property color secondary: "#416ef8"
    property bool minimal: false
    Behavior on accent { ColorAnimation { duration: 280 } }
    Behavior on secondary { ColorAnimation { duration: 280 } }

    Rectangle {
        anchors.centerIn: parent
        width: orb.minimal ? 16 : 38
        height: width
        radius: width / 2
        scale: mouse.pressed ? 0.90 : mouse.containsMouse ? 1.08 : 1.0
        Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
        color: "#db111622"

        Rectangle {
            anchors.centerIn: parent
            width: parent.width * 0.72
            height: width
            radius: width / 2
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.alpha(orb.accent, 0.72) }
                GradientStop { position: 0.65; color: Qt.alpha(orb.secondary, 0.38) }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }

        Rectangle {
            anchors.centerIn: parent
            width: parent.width * 0.28
            height: width
            radius: width / 2
            color: Qt.lighter(orb.accent, 1.5)
            opacity: 0.82
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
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
