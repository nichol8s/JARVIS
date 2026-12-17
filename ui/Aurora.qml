import QtQuick
import QtQuick.Effects

Item {
    id: glass
    required property var controller
    property real cornerRadius: 26
    property color base: controller.phase === "error" ? "#e86a58" : controller.accent
    property color second: controller.secondary
    property color gleam: controller.halo
    property real wave: controller.t
    property real bias: controller.workingBias
    property real energy: controller.aurora * (
        controller.phase === "listening" ? 1.08 + controller.level * 0.42
        : controller.phase === "thinking" ? 1.18
        : controller.phase === "executing" ? 1.12
        : controller.phase === "success" ? 0.96
        : 0.86
    )
    Behavior on energy { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

    Item {
        id: maskShape
        anchors.fill: parent
        visible: false
        layer.enabled: true
        Rectangle {
            anchors.fill: parent
            radius: glass.cornerRadius
            color: "white"
        }
    }

    Item {
        id: opticalLayer
        anchors.fill: parent
        visible: false
        layer.enabled: true

        // Dark smoked optical glass base (no outer border)
        Rectangle {
            anchors.fill: parent
            radius: glass.cornerRadius
            color: controller.surface
        }

        // Subtle vertical glass depth gradient
        Rectangle {
            anchors.fill: parent
            radius: glass.cornerRadius
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#14ffffff" }
                GradientStop { position: 0.40; color: "#02ffffff" }
                GradientStop { position: 1.0; color: "#26000000" }
            }
        }

        // Primary 2D radial aurora bloom (painted once per color change, animated on GPU)
        Canvas {
            id: bloomA
            property color tint: glass.base
            property color edgeTint: glass.second
            property real orbit: glass.wave
            property real dirOffset: controller.phase === "executing" ? glass.bias * 0.24 * parent.width : 0
            width: Math.max(parent.width * 0.92, 92)
            height: Math.max(parent.height * 1.65, 92)
            x: parent.width * (0.16 + 0.14 * Math.sin(orbit) * controller.motion) + dirOffset - width * 0.36
            y: parent.height * (0.64 + 0.10 * Math.cos(orbit * 1.3) * controller.motion) - height * 0.45
            opacity: Math.min(0.92, 0.62 * glass.energy)
            onTintChanged: requestPaint()
            onEdgeTintChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                if (width <= 0 || height <= 0) return
                let c = getContext("2d")
                c.reset()
                c.scale(width / 2, height / 2)
                let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                g.addColorStop(0.0, Qt.alpha(tint, 0.85))
                g.addColorStop(0.45, Qt.alpha(edgeTint, 0.38))
                g.addColorStop(1.0, Qt.alpha(edgeTint, 0.0))
                c.fillStyle = g
                c.fillRect(0, 0, 2, 2)
            }
        }

        // Secondary 2D radial aurora bloom (counter-drifting)
        Canvas {
            id: bloomB
            property color tint: glass.second
            property color edgeTint: glass.gleam
            property real orbit: glass.wave + 1.9
            width: Math.max(parent.width * 0.86, 86)
            height: Math.max(parent.height * 1.5, 86)
            x: parent.width * (0.56 - 0.15 * Math.cos(orbit) * controller.motion) - width * 0.42
            y: parent.height * (0.52 + 0.11 * Math.sin(orbit) * controller.motion) - height * 0.44
            opacity: Math.min(0.88, 0.56 * glass.energy)
            onTintChanged: requestPaint()
            onEdgeTintChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                if (width <= 0 || height <= 0) return
                let c = getContext("2d")
                c.reset()
                c.scale(width / 2, height / 2)
                let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                g.addColorStop(0.0, Qt.alpha(tint, 0.82))
                g.addColorStop(0.5, Qt.alpha(edgeTint, 0.30))
                g.addColorStop(1.0, Qt.alpha(edgeTint, 0.0))
                c.fillStyle = g
                c.fillRect(0, 0, 2, 2)
            }
        }

        // Upper-right halo refraction crest
        Canvas {
            id: bloomC
            property color tint: glass.gleam
            property color edgeTint: glass.base
            property real orbit: glass.wave * 1.35
            width: Math.max(parent.width * 0.62, 68)
            height: Math.max(parent.height * 1.15, 68)
            x: parent.width * (0.72 - 0.12 * Math.sin(orbit) * controller.motion) - width * 0.42
            y: -height * 0.32
            opacity: Math.min(0.75, 0.38 * glass.energy * (0.6 + controller.refraction * 0.6))
            onTintChanged: requestPaint()
            onEdgeTintChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                if (width <= 0 || height <= 0) return
                let c = getContext("2d")
                c.reset()
                c.scale(width / 2, height / 2)
                let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                g.addColorStop(0.0, Qt.alpha(tint, 0.72))
                g.addColorStop(0.55, Qt.alpha(edgeTint, 0.22))
                g.addColorStop(1.0, Qt.alpha(edgeTint, 0.0))
                c.fillStyle = g
                c.fillRect(0, 0, 2, 2)
            }
        }

        // Directional working stream / thinking fold energy
        Canvas {
            visible: controller.phase === "thinking" || controller.phase === "executing"
            property color tint: glass.base
            property real sweep: controller.phase === "executing"
                ? 0.5 + 0.32 * glass.bias + 0.12 * Math.sin(glass.wave * 2.2)
                : 0.5 + 0.26 * Math.sin(glass.wave * 1.8)
            width: Math.max(parent.width * 0.48, 56)
            height: Math.max(parent.height * 1.1, 56)
            x: parent.width * sweep - width / 2
            y: parent.height * 0.5 - height / 2
            opacity: 0.44 * glass.energy
            onTintChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                if (width <= 0 || height <= 0) return
                let c = getContext("2d")
                c.reset()
                c.scale(width / 2, height / 2)
                let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                g.addColorStop(0.0, Qt.alpha(tint, 0.85))
                g.addColorStop(0.55, Qt.alpha(tint, 0.22))
                g.addColorStop(1.0, Qt.alpha(tint, 0.0))
                c.fillStyle = g
                c.fillRect(0, 0, 2, 2)
            }
        }

        // Micro-particles gently drifting inside the optical volume
        Repeater {
            model: 6
            Rectangle {
                required property int index
                property real phaseOffset: index * 1.047
                width: index % 2 === 0 ? 2.2 : 1.6
                height: width
                radius: width / 2
                color: index % 3 === 0 ? Qt.lighter(glass.base, 1.45) : "#e8f6ff"
                x: parent.width * (0.18 + 0.64 * (0.5 + 0.45 * Math.sin(glass.wave * 0.8 + phaseOffset)))
                y: parent.height * (0.22 + 0.56 * (0.5 + 0.45 * Math.cos(glass.wave * 1.1 + phaseOffset * 1.3)))
                opacity: (0.12 + 0.20 * (0.5 + 0.5 * Math.sin(glass.wave * 2.1 + phaseOffset))) * Math.min(1.2, glass.energy)
            }
        }

        // Static optical grain (repaints only on size change)
        Canvas {
            anchors.fill: parent
            opacity: controller.grain * 0.42
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                if (width <= 0 || height <= 0) return
                let c = getContext("2d")
                c.reset()
                c.fillStyle = "rgba(255,255,255,0.16)"
                let count = Math.min(800, Math.round(width * height * 0.06))
                for (let i = 0; i < count; i++) {
                    c.fillRect((i * 73.13 % 1) * width, (i * 37.89 % 1) * height, 1, 1)
                }
            }
        }

        // Partial specular edge highlight along upper rim (no full border)
        Rectangle {
            x: Math.min(18, parent.width * 0.22)
            y: 0.5
            width: Math.max(12, parent.width - x * 2)
            height: 1.0
            radius: 0.5
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "#00ffffff" }
                GradientStop { position: 0.24; color: "#44ffffff" }
                GradientStop { position: 0.62; color: "#12ffffff" }
                GradientStop { position: 1.0; color: "#00ffffff" }
            }
        }

        // Override central pulse flash
        Rectangle {
            anchors.fill: parent
            radius: glass.cornerRadius
            color: controller.overdrive ? "#fff4f5" : "#ffffff"
            opacity: controller.flash * 0.45
        }
    }

    MultiEffect {
        anchors.fill: opticalLayer
        source: opticalLayer
        maskEnabled: true
        maskSource: maskShape
        maskThresholdMin: 0.45
        maskSpreadAtMin: 0.35
    }
}
