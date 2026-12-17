import QtQuick

Item {
    id: scene
    property string phase: "dormant"
    property color accent: "#64dce6"
    property color secondary: "#416ef8"
    property color halo: "#9572de"
    property real speed: 1.0
    property bool overdrive: false
    property real pulse: 0.0
    property real level: 0.0
    property real strength: 0.76
    property real motion: 1.0
    property real workingBias: 0.0
    property real t: 0.0
    property real wakeProgress: 0.0

    readonly property bool activeVisual: !["dormant", "deactivating"].includes(phase)

    onPhaseChanged: {
        if (phase === "activating") {
            wakeProgress = 0.0
            wakeAnim.restart()
        }
    }

    onOverdriveChanged: {
        if (motion > 0)
            burst.restart()
    }

    NumberAnimation {
        id: wakeAnim
        target: scene
        property: "wakeProgress"
        from: 0.0; to: 1.0
        duration: scene.motion > 0 ? 520 : 0
        easing.type: Easing.BezierSpline
        easing.bezierCurve: [0.16, 1.0, 0.3, 1.0, 1.0, 1.0]
    }

    SequentialAnimation {
        id: burst
        NumberAnimation { target: scene; property: "pulse"; to: 0.9; duration: 110; easing.type: Easing.OutQuad }
        NumberAnimation { target: scene; property: "pulse"; to: 0.0; duration: 480; easing.type: Easing.OutCubic }
    }

    Behavior on accent { ColorAnimation { duration: 280 } }
    Behavior on secondary { ColorAnimation { duration: 280 } }
    Behavior on halo { ColorAnimation { duration: 280 } }
    Behavior on level { NumberAnimation { duration: 110 } }
    Behavior on workingBias { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }

    opacity: activeVisual ? strength * (phase === "speaking" ? 0.56 : 0.84) : 0.0
    Behavior on opacity { NumberAnimation { duration: 380; easing.type: Easing.OutCubic } }

    NumberAnimation on t {
        from: 0; to: 2 * Math.PI
        duration: Math.round(16000 / Math.max(0.25, speed))
        loops: Animation.Infinite
        running: phase !== "dormant" && motion > 0 && strength > 0
    }

    // 1. Bottom-center cradle aurora behind Companion Core (sparse, organic)
    Item {
        x: Math.round(scene.width * 0.5 + scene.workingBias * scene.width * 0.06 - width / 2)
        y: scene.height - height * 0.52
        width: Math.min(scene.width * 0.44, 620)
        height: 150
        opacity: (0.45 + 0.32 * scene.level + 0.25 * scene.pulse) * Math.min(1.0, scene.wakeProgress * 1.4)
        scale: 0.92 + 0.14 * scene.level + 0.08 * scene.pulse + 0.05 * scene.motion * Math.sin(scene.t)

        Canvas {
            anchors.fill: parent
            property color tint: scene.accent
            property color second: scene.secondary
            onTintChanged: requestPaint()
            onSecondChanged: requestPaint()
            onWidthChanged: requestPaint()
            onPaint: {
                let c = getContext("2d")
                c.reset(); c.scale(width / 2, height / 2)
                let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                g.addColorStop(0, Qt.alpha(tint, 0.52))
                g.addColorStop(0.45, Qt.alpha(second, 0.22))
                g.addColorStop(1, Qt.alpha(second, 0))
                c.fillStyle = g; c.fillRect(0, 0, 2, 2)
            }
        }
    }

    // 2. Bottom-left organic corner wisp (propagates softly after center wakes)
    Item {
        property real delayFactor: Math.max(0.0, Math.min(1.0, (scene.wakeProgress - 0.18) / 0.82))
        property real sideBias: Math.max(0.45, 1.0 - scene.workingBias * 0.45)
        x: -width * 0.32 + scene.width * 0.06 * scene.motion * Math.sin(scene.t * 0.9)
        y: scene.height - height * 0.56
        width: scene.width * 0.34
        height: 140
        opacity: 0.36 * delayFactor * sideBias * (0.82 + 0.18 * Math.cos(scene.t * 1.3))
        scale: 0.9 + 0.18 * scene.level + 0.15 * scene.pulse

        Canvas {
            anchors.fill: parent
            property color tint: scene.secondary
            property color glow: scene.halo
            onTintChanged: requestPaint()
            onGlowChanged: requestPaint()
            onWidthChanged: requestPaint()
            onPaint: {
                let c = getContext("2d")
                c.reset(); c.scale(width / 2, height / 2)
                let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                g.addColorStop(0, Qt.alpha(tint, 0.58))
                g.addColorStop(0.5, Qt.alpha(glow, 0.20))
                g.addColorStop(1, Qt.alpha(glow, 0))
                c.fillStyle = g; c.fillRect(0, 0, 2, 2)
            }
        }
    }

    // 3. Bottom-right organic corner wisp
    Item {
        property real delayFactor: Math.max(0.0, Math.min(1.0, (scene.wakeProgress - 0.18) / 0.82))
        property real sideBias: Math.max(0.45, 1.0 + scene.workingBias * 0.45)
        x: scene.width - width * 0.68 - scene.width * 0.06 * scene.motion * Math.cos(scene.t * 0.9)
        y: scene.height - height * 0.56
        width: scene.width * 0.34
        height: 140
        opacity: 0.36 * delayFactor * sideBias * (0.82 + 0.18 * Math.sin(scene.t * 1.4))
        scale: 0.9 + 0.18 * scene.level + 0.15 * scene.pulse

        Canvas {
            anchors.fill: parent
            property color tint: scene.accent
            property color glow: scene.halo
            onTintChanged: requestPaint()
            onGlowChanged: requestPaint()
            onWidthChanged: requestPaint()
            onPaint: {
                let c = getContext("2d")
                c.reset(); c.scale(width / 2, height / 2)
                let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                g.addColorStop(0, Qt.alpha(tint, 0.54))
                g.addColorStop(0.5, Qt.alpha(glow, 0.18))
                g.addColorStop(1, Qt.alpha(glow, 0))
                c.fillStyle = g; c.fillRect(0, 0, 2, 2)
            }
        }
    }

    // 4. Lower-side wisps ONLY (lower 32% of screen; top and upper 68% stay completely clean)
    Repeater {
        model: 2
        Item {
            required property int index
            property real isRight: index === 1
            property real delayFactor: Math.max(0.0, Math.min(1.0, (scene.wakeProgress - 0.38) / 0.62))
            property real sideFocus: isRight ? Math.max(0.4, 1.0 + scene.workingBias * 0.6) : Math.max(0.4, 1.0 - scene.workingBias * 0.6)
            x: isRight ? scene.width - width * 0.5 : -width * 0.5
            y: scene.height * (0.68 + 0.05 * scene.motion * Math.sin(scene.t + index * 2.1))
            width: 110
            height: scene.height * 0.30
            opacity: 0.24 * delayFactor * sideFocus * (0.8 + 0.2 * Math.sin(scene.t * 1.6 + index))

            Canvas {
                anchors.fill: parent
                property color tint: index === 0 ? scene.secondary : scene.accent
                onTintChanged: requestPaint()
                onHeightChanged: requestPaint()
                onPaint: {
                    let c = getContext("2d")
                    c.reset(); c.scale(width / 2, height / 2)
                    let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                    g.addColorStop(0, Qt.alpha(tint, 0.52))
                    g.addColorStop(0.5, Qt.alpha(tint, 0.16))
                    g.addColorStop(1, Qt.alpha(tint, 0))
                    c.fillStyle = g; c.fillRect(0, 0, 2, 2)
                }
            }
        }
    }
}
