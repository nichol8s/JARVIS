import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string phase: "dormant"
    property string detail: ""
    property string fullText: ""
    property string fullHtml: ""
    property bool hasCode: false
    property string searchQuery: ""
    property bool searchOpen: false
    property string contextTag: ""
    property bool overdriveOnline: false
    property bool expanded: false
    property string artifactPath: ""
    property string artifactFormat: ""
    property string artifactTitle: ""
    property string artifactMeta: ""
    property color accent: "#64dce6"
    property color secondary: "#416ef8"
    property color halo: "#9572de"
    property bool overdrive: false
    property real speed: 1
    property real grain: 0.22
    property real refraction: 0.30
    property real aurora: 0.66
    property bool observing: false
    property bool interactive: false
    property real workingBias: 0.0
    property real scaleFactor: 1.0
    property color surface: "#d9141822"
    property real glow: 0.65
    property real motion: 1.0
    property real level: 0.0
    property real t: 0.0
    property bool review: false
    property bool minimal: false
    property real flash: 0.0
    property real corePulse: 1.0
    property real enterScale: 0.35

    readonly property int durMicro: motion > 0 ? 140 : 0
    readonly property int durFast: motion > 0 ? 210 : 0
    readonly property int durStd: motion > 0 ? 320 : 0
    readonly property int durExpand: motion > 0 ? 440 : 0

    property bool typing: field.text.length > 0
    property bool ready: ["activating", "ready", "listening", "success", "speaking", "error"].includes(phase)
    property bool activeVisual: !["dormant", "deactivating"].includes(phase)
    property bool hasArtifact: artifactPath.length > 0 && ["success", "speaking"].includes(phase) && !interactive && !expanded

    property string displayDetail: {
        if (phase === "thinking" && (detail === "Thinking…" || detail === ""))
            return overdriveOnline ? "OVERDRIVE  /  Thinking" : minimal ? "" : "Thinking"
        if ((phase === "activating" || phase === "listening") && detail === "Starting microphone…")
            return ""
        return detail.replace(/^\s{0,3}#{1,6}\s+/gm, "").replace(/\*\*/g, "")
    }

    property string effectiveFullText: fullText.length > 0 ? fullText : displayDetail
    property bool isLongResponse: (label.truncated || effectiveFullText.length > 220 || effectiveFullText.split("\n").length > 3) && (["success", "speaking"].includes(phase) || (phase === "thinking" && fullText.length > 0)) && !interactive
    property bool canStop: ["thinking", "executing", "speaking"].includes(phase) && !interactive && !review
    property bool hasCompactActions: !expanded && !interactive && !review && !hasArtifact && (isLongResponse || canStop)

    property bool compactCore: !interactive && !review && !expanded && !hasArtifact && (
        phase === "activating"
        || phase === "deactivating"
        || ((phase === "ready" || phase === "listening" || phase === "transcribing") && displayDetail === "")
        || (minimal && phase === "thinking" && displayDetail === "")
    )

    property real coreDiameter: Math.round(52 * scaleFactor)
    property real maxTextWidth: Math.min(root.width - 120, Math.round(410 * scaleFactor))

    property rect bounds: Qt.rect(
        Math.round(frame.x - 12),
        Math.round(frame.y - 12),
        Math.round(frame.width + 24),
        Math.round(frame.height + 24)
    )

    property rect hitRect: {
        if (interactive || review || expanded || hasArtifact)
            return Qt.rect(Math.round(frame.x), Math.round(frame.y), Math.round(frame.width), Math.round(frame.height))
        if (hasCompactActions)
            return Qt.rect(Math.round(frame.x + compactBar.x), Math.round(frame.y + compactBar.y), Math.round(compactBar.width), Math.round(compactBar.height))
        return Qt.rect(0, 0, 0, 0)
    }

    property rect morePillRect: isLongResponse && !expanded && !hasArtifact && !interactive
        ? Qt.rect(Math.round(frame.x + compactBar.x + detailsPill.x), Math.round(frame.y + compactBar.y + detailsPill.y), Math.round(detailsPill.width), Math.round(detailsPill.height))
        : Qt.rect(0, 0, 0, 0)
    property rect copyPillRect: isLongResponse && !expanded && !hasArtifact && !interactive
        ? Qt.rect(Math.round(frame.x + compactBar.x + compactCopyPill.x), Math.round(frame.y + compactBar.y + compactCopyPill.y), Math.round(compactCopyPill.width), Math.round(compactCopyPill.height))
        : Qt.rect(0, 0, 0, 0)
    property rect stopPillRect: canStop && !expanded && !hasArtifact && !interactive
        ? Qt.rect(Math.round(frame.x + compactBar.x + compactStopPill.x), Math.round(frame.y + compactBar.y + compactStopPill.y), Math.round(compactStopPill.width), Math.round(compactStopPill.height))
        : Qt.rect(0, 0, 0, 0)

    signal submitted(string query)
    signal inputRequested()
    signal cancel()
    signal editing()
    signal listenAgain()
    signal expand()
    signal collapse()
    signal stopRequested()
    signal copyRequested()
    signal copyCodeRequested()
    signal readAloudRequested()
    signal saveRequested()
    signal exportRequested(string fmt)
    signal regenerateRequested()
    signal continueRequested()
    signal followUpRequested()
    signal searchUpdated(string term)
    signal openArtifactRequested()
    signal revealArtifactRequested()
    signal dropped(string path)

    function formatDisplayMarkdown(raw) {
        if (!raw) return ""
        let out = raw
        // Clean display math blocks $$...$$ and inline $...$ into readable Unicode notation for TextEdit.MarkdownText
        function cleanLatex(expr) {
            return expr
                .replace(/\\text\{([^}]*)\}/g, "$1")
                .replace(/\\frac\{([^}]*)\}\{([^}]*)\}/g, "($1) / ($2)")
                .replace(/\\sqrt\{([^}]*)\}/g, "√($1)")
                .replace(/\\cdot/g, "·")
                .replace(/\\times/g, "×")
                .replace(/\\quad/g, "  ")
                .replace(/\\left\(/g, "(")
                .replace(/\\right\)/g, ")")
                .replace(/\\rightarrow/g, "→")
                .replace(/\\le/g, "≤")
                .replace(/\\ge/g, "≥")
                .replace(/\\approx/g, "≈")
                .replace(/\\sum/g, "∑")
                .replace(/\\([A-Za-z]+)/g, "$1")
                .trim()
        }
        out = out.replace(/\$\$([\s\S]*?)\$\$/g, (_, m) => "\n> `" + cleanLatex(m).replace(/\n+/g, " ") + "`\n")
        out = out.replace(/\$([^$\n]{1,160}?)\$/g, (_, m) => "`" + cleanLatex(m) + "`")
        return out
    }

    function scrollBy(delta) {
        let maxY = Math.max(0, scroller.contentHeight - scroller.height)
        scroller.contentY = Math.max(0, Math.min(maxY, scroller.contentY + delta))
    }

    function reset() {
        review = false
        expanded = false
        searchOpen = false
        searchQuery = ""
        fullText = ""
        fullHtml = ""
        hasCode = false
        contextTag = ""
        artifactPath = ""
        artifactFormat = ""
        artifactTitle = ""
        artifactMeta = ""
        field.clear()
        if (interactive)
            field.forceActiveFocus()
        else
            field.focus = false
    }

    function suggest(value) {
        field.text = value
        review = true
        if (interactive) {
            field.forceActiveFocus()
            field.selectAll()
        }
    }

    function editCommand(value) {
        review = false
        field.text = value
        focusInput()
        field.selectAll()
    }

    function focusInput() {
        interactive = true
        field.forceActiveFocus()
    }

    function clearInputFocus() {
        interactive = false
        field.focus = false
    }

    onPhaseChanged: {
        if (phase === "activating") {
            enterScale = 0.35
            enterAnim.restart()
        } else if (phase === "success" && motion > 0) {
            completionAnim.restart()
        }
    }

    onOverdriveChanged: {
        if (motion > 0)
            overrideAnim.restart()
    }

    SequentialAnimation {
        id: enterAnim
        NumberAnimation {
            target: root
            property: "enterScale"
            from: 0.35; to: 1.0
            duration: 420
            easing.type: Easing.BezierSpline
            easing.bezierCurve: [0.16, 1.0, 0.3, 1.0, 1.0, 1.0]
        }
    }

    SequentialAnimation {
        id: completionAnim
        NumberAnimation { target: root; property: "corePulse"; to: 1.16; duration: 130; easing.type: Easing.OutCubic }
        NumberAnimation { target: root; property: "corePulse"; to: 1.0; duration: 280; easing.type: Easing.OutCubic }
    }

    SequentialAnimation {
        id: overrideAnim
        ParallelAnimation {
            NumberAnimation { target: root; property: "corePulse"; to: 0.58; duration: 105; easing.type: Easing.InCubic }
            NumberAnimation { target: root; property: "flash"; to: 1.0; duration: 95; easing.type: Easing.OutQuad }
        }
        ParallelAnimation {
            NumberAnimation {
                target: root; property: "corePulse"; to: 1.0
                duration: 300
                easing.type: Easing.BezierSpline
                easing.bezierCurve: [0.16, 1.0, 0.3, 1.0, 1.0, 1.0]
            }
            NumberAnimation { target: root; property: "flash"; to: 0.0; duration: 360; easing.type: Easing.OutCubic }
        }
    }

    Behavior on accent { ColorAnimation { duration: root.durStd } }
    Behavior on secondary { ColorAnimation { duration: root.durStd } }
    Behavior on halo { ColorAnimation { duration: root.durStd } }
    Behavior on surface { ColorAnimation { duration: root.durStd } }
    Behavior on level { NumberAnimation { duration: 100 } }
    Behavior on workingBias { NumberAnimation { duration: root.durExpand; easing.type: Easing.OutCubic } }

    opacity: activeVisual ? 1.0 : 0.0
    Behavior on opacity {
        NumberAnimation {
            duration: activeVisual ? 260 : 320
            easing.type: Easing.OutCubic
        }
    }

    NumberAnimation on t {
        running: phase !== "dormant" && motion > 0
        from: 0; to: Math.PI * 2
        duration: Math.round((phase === "thinking" ? 4800 : 10800) / Math.max(0.25, speed))
        loops: Animation.Infinite
    }

    // Off-screen measurement for smooth continuous width/height morphing
    Text {
        id: measureLabel
        visible: false
        width: root.maxTextWidth
        text: root.displayDetail
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        font { family: "Segoe UI Variable"; pixelSize: 15; weight: Font.Normal }
    }

    property bool hasBadge: root.observing || root.overdrive

    property real targetWidth: {
        if (compactCore)
            return coreDiameter + (phase === "listening" ? level * 8 : 0)
        if (expanded)
            return Math.min(root.width - 28, Math.round(640 * scaleFactor))
        if (hasArtifact)
            return Math.min(root.width - 36, Math.round(450 * scaleFactor))
        if (interactive || review)
            return Math.min(root.width - 36, Math.round(420 * scaleFactor))
        let contentW = Math.ceil(measureLabel.contentWidth)
        let actionW = hasCompactActions ? Math.max(96, Math.ceil(compactBar.width) + 22) : 0
        let minW = Math.max(hasBadge ? 148 : 112, 68 + actionW + (contentW < 100 && canStop ? 36 : 0))
        let extraRight = isLongResponse ? 38 : 22
        return Math.max(minW, Math.min(root.width - 36, 56 + contentW + extraRight))
    }

    property real targetHeight: {
        if (compactCore)
            return coreDiameter + (phase === "listening" ? level * 8 : 0)
        if (expanded)
            return Math.min(root.height - 28, Math.round(420 * scaleFactor))
        if (hasArtifact)
            return 94
        if (review)
            return 98
        if (interactive)
            return 54
        let badgeH = hasBadge ? 20 : 0
        let textH = Math.min(66, Math.ceil(measureLabel.contentHeight))
        let detailsH = hasCompactActions ? 34 : 0
        return Math.max(coreDiameter, Math.min(160, 28 + badgeH + textH + detailsH))
    }

    // Soft 2D radial ambient bloom behind the core (zero rectangular clipping)
    Canvas {
        id: outerGlow
        property color tint: root.overdrive ? root.accent : root.secondary
        property color mid: root.accent
        x: Math.round(frame.x + frame.width / 2 - width / 2 + workingBias * 10)
        y: Math.round(frame.y + frame.height / 2 - height / 2)
        width: frame.width + 52
        height: frame.height + 44
        opacity: root.opacity * (0.26 + 0.26 * root.glow) * (phase === "listening" ? 1 + level * 0.35 : 1)
        onTintChanged: requestPaint()
        onMidChanged: requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            if (width <= 0 || height <= 0) return
            let c = getContext("2d")
            c.reset()
            c.scale(width / 2, height / 2)
            let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
            g.addColorStop(0.0, Qt.alpha(tint, 0.42))
            g.addColorStop(0.5, Qt.alpha(mid, 0.14))
            g.addColorStop(1.0, Qt.alpha(mid, 0.0))
            c.fillStyle = g
            c.fillRect(0, 0, 2, 2)
        }
    }

    // Subtle soft shadow aligned to frame scale (never oversized or muddy on light pages)
    Rectangle {
        visible: !root.compactCore && root.activeVisual
        x: Math.round(frame.x - 2)
        y: Math.round(frame.y + 2)
        width: Math.round(frame.width + 4)
        height: Math.round(frame.height + 4)
        radius: frame.radius + 2
        scale: frame.scale
        color: Qt.rgba(0, 0, 0, 0.10)
        opacity: root.opacity
    }

    Item {
        id: frame
        width: root.targetWidth
        height: root.targetHeight
        x: Math.round((root.width - width) / 2 + (compactCore ? root.workingBias * 18 : 0))
        y: Math.round(root.height - height - 16)
        property real radius: compactCore ? height / 2 : (height <= 64 ? height / 2 : 24)
        scale: (phase === "deactivating" ? 0.86 : root.enterScale) * (1.0 - 0.03 * root.flash)

        Behavior on width {
            NumberAnimation {
                duration: root.durExpand
                easing.type: Easing.BezierSpline
                easing.bezierCurve: [0.16, 1.0, 0.3, 1.0, 1.0, 1.0]
            }
        }
        Behavior on height {
            NumberAnimation {
                duration: root.durExpand
                easing.type: Easing.BezierSpline
                easing.bezierCurve: [0.16, 1.0, 0.3, 1.0, 1.0, 1.0]
            }
        }
        Behavior on radius {
            NumberAnimation {
                duration: root.durStd
                easing.type: Easing.OutCubic
            }
        }
        Behavior on x {
            NumberAnimation {
                duration: root.durExpand
                easing.type: Easing.BezierSpline
                easing.bezierCurve: [0.16, 1.0, 0.3, 1.0, 1.0, 1.0]
            }
        }
        Behavior on scale {
            NumberAnimation {
                duration: root.durFast
                easing.type: Easing.OutCubic
            }
        }

        Aurora {
            anchors.fill: parent
            controller: root
            cornerRadius: frame.radius
            opacity: 0.94 + 0.06 * root.glow
        }

        // Living Companion Core (organic energy nucleus, NOT a generic icon or ring)
        Item {
            id: coreNucleus
            property real size: root.compactCore ? Math.min(frame.width, frame.height) * 0.62 : 28
            width: size; height: size
            x: root.compactCore ? Math.round((frame.width - width) / 2) : 14
            y: root.compactCore ? Math.round((frame.height - height) / 2) : (root.expanded ? 14 : Math.round((frame.height - height) / 2))
            scale: root.corePulse * (
                root.phase === "listening" ? (1.0 + root.level * 0.26)
                : root.phase === "executing" ? 0.92
                : root.phase === "thinking" ? (1.0 + 0.05 * Math.sin(root.t * 2.0))
                : 1.0
            )

            Behavior on x {
                NumberAnimation {
                    duration: root.durExpand
                    easing.type: Easing.BezierSpline
                    easing.bezierCurve: [0.16, 1.0, 0.3, 1.0, 1.0, 1.0]
                }
            }
            Behavior on size { NumberAnimation { duration: root.durStd; easing.type: Easing.OutCubic } }
            Behavior on scale { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }

            // Outer soft core aura (2D radial)
            Canvas {
                anchors.centerIn: parent
                width: parent.width * 1.65
                height: width
                property color tint: root.phase === "error" ? "#ff7b61" : root.accent
                property color second: root.secondary
                onTintChanged: requestPaint()
                onSecondChanged: requestPaint()
                onWidthChanged: requestPaint()
                onPaint: {
                    if (width <= 0) return
                    let c = getContext("2d")
                    c.reset(); c.scale(width / 2, width / 2)
                    let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                    g.addColorStop(0.0, Qt.alpha(tint, 0.56))
                    g.addColorStop(0.55, Qt.alpha(second, 0.18))
                    g.addColorStop(1.0, Qt.alpha(second, 0.0))
                    c.fillStyle = g; c.fillRect(0, 0, 2, 2)
                }
            }

            // Counter-rotating organic aurora membrane A
            Rectangle {
                anchors.centerIn: parent
                width: parent.width * (0.94 + 0.08 * Math.sin(root.t * 1.7) * root.motion)
                height: parent.height * (0.76 + 0.10 * Math.cos(root.t * 1.3) * root.motion)
                radius: Math.min(width, height) / 2
                rotation: root.motion * (root.phase === "thinking" ? root.t * 52 : 18 * Math.sin(root.t * 0.9))
                color: Qt.alpha(root.accent, 0.36)
            }

            // Counter-rotating organic aurora membrane B
            Rectangle {
                anchors.centerIn: parent
                width: parent.width * (0.74 + 0.10 * Math.cos(root.t * 1.9) * root.motion)
                height: parent.height * (0.92 + 0.08 * Math.sin(root.t * 1.5) * root.motion)
                radius: Math.min(width, height) / 2
                rotation: -root.motion * (root.phase === "thinking" ? root.t * 44 : 22 * Math.cos(root.t * 0.8))
                color: Qt.alpha(root.halo, 0.34)
            }

            // Luminous 2D radial heart (white-hot briefly during Override transition)
            Canvas {
                anchors.centerIn: parent
                width: parent.width * (0.64 + 0.18 * root.level + 0.25 * root.flash)
                height: width
                property color coreCol: root.flash > 0.1 ? "#ffffff" : Qt.lighter(root.accent, 1.55)
                property color outerCol: root.accent
                onCoreColChanged: requestPaint()
                onOuterColChanged: requestPaint()
                onWidthChanged: requestPaint()
                onPaint: {
                    if (width <= 0) return
                    let c = getContext("2d")
                    c.reset(); c.scale(width / 2, width / 2)
                    let g = c.createRadialGradient(1, 1, 0, 1, 1, 1)
                    g.addColorStop(0.0, Qt.alpha(coreCol, 0.96))
                    g.addColorStop(0.45, Qt.alpha(outerCol, 0.50))
                    g.addColorStop(1.0, Qt.alpha(outerCol, 0.0))
                    c.fillStyle = g; c.fillRect(0, 0, 2, 2)
                }
            }
        }

        // Subtle micro-tag ONLY for special states (Override or Screen Context)
        Text {
            id: stateTag
            visible: !root.compactCore && root.hasBadge && !root.interactive
            opacity: visible ? 1.0 : 0.0
            Behavior on opacity { NumberAnimation { duration: root.durMicro } }
            x: 54
            y: 11
            text: root.observing ? "SCREEN CONTEXT" : "OVERRIDE"
            color: root.overdrive ? "#ffb5c0" : Qt.lighter(root.accent, 1.32)
            font {
                family: "Segoe UI Variable"
                pixelSize: 10
                weight: Font.DemiBold
                letterSpacing: 1.2
            }
        }

        // Clean compact preview / status text
        Text {
            id: label
            visible: !root.compactCore && !root.interactive && !root.expanded && !root.hasArtifact && root.displayDetail.length > 0
            opacity: visible ? 1.0 : 0.0
            Behavior on opacity { NumberAnimation { duration: root.durFast } }
            x: 54
            y: root.hasBadge ? 27 : (root.hasCompactActions ? 10 : (lineCount <= 1 ? Math.round((parent.height - contentHeight) / 2) : 12))
            width: parent.width - 74
            text: root.displayDetail
            textFormat: Text.PlainText
            color: root.phase === "thinking" ? "#c2cad8" : "#f2f5fa"
            font {
                family: "Segoe UI Variable"
                pixelSize: 15
                weight: Font.Normal
            }
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
        }

        // Compact contextual actions (More ↓, Copy, Stop) — zero overlap with text
        Row {
            id: compactBar
            visible: root.hasCompactActions
            x: parent.width - width - 14
            y: parent.height - height - 7
            spacing: 6

            Rectangle {
                id: compactCopyPill
                Accessible.role: Accessible.Button
                Accessible.name: "Copy answer"
                Accessible.onPressAction: root.copyRequested()
                visible: root.isLongResponse
                width: copyPillText.implicitWidth + 14
                height: 22
                radius: 11
                color: Qt.alpha(root.accent, copyPillMouse.containsMouse ? 0.28 : 0.13)
                Text {
                    id: copyPillText
                    anchors.centerIn: parent
                    text: "Copy"
                    color: "#e6edf8"
                    font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.Medium }
                }
                MouseArea {
                    id: copyPillMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.copyRequested()
                }
            }

            Rectangle {
                id: compactStopPill
                Accessible.role: Accessible.Button
                Accessible.name: "Stop"
                Accessible.onPressAction: root.stopRequested()
                visible: root.canStop
                width: stopPillText.implicitWidth + 14
                height: 22
                radius: 11
                color: Qt.alpha("#f36c7e", stopPillMouse.containsMouse ? 0.34 : 0.18)
                Text {
                    id: stopPillText
                    anchors.centerIn: parent
                    text: "Stop"
                    color: "#ffd6dc"
                    font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.DemiBold }
                }
                MouseArea {
                    id: stopPillMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.stopRequested()
                }
            }

            Rectangle {
                id: detailsPill
                Accessible.role: Accessible.Button
                Accessible.name: "Show full response"
                Accessible.onPressAction: root.expand()
                visible: root.isLongResponse
                width: detailsText.implicitWidth + 18
                height: 22
                radius: 11
                color: Qt.alpha(root.accent, detailsMouse.containsMouse ? 0.30 : 0.16)
                Text {
                    id: detailsText
                    anchors.centerIn: parent
                    text: "More ↓"
                    color: Qt.lighter(root.accent, 1.38)
                    font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.DemiBold }
                }
                MouseArea {
                    id: detailsMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.expand()
                }
            }
        }

        // Artifact creation preview card ([Open] [Show in folder])
        Item {
            visible: root.hasArtifact
            x: 54
            y: 12
            width: parent.width - 70
            height: parent.height - 24

            Row {
                anchors.top: parent.top
                spacing: 8
                Rectangle {
                    width: fmtLabel.implicitWidth + 14
                    height: 20
                    radius: 6
                    color: Qt.alpha(root.accent, 0.22)
                    Text {
                        id: fmtLabel
                        anchors.centerIn: parent
                        text: root.artifactFormat || "FILE"
                        color: Qt.lighter(root.accent, 1.4)
                        font { family: "Segoe UI Variable"; pixelSize: 10; weight: Font.Bold }
                    }
                }
                Text {
                    text: root.artifactTitle
                    color: "#f4f7fc"
                    font { family: "Segoe UI Variable"; pixelSize: 14; weight: Font.DemiBold }
                    elide: Text.ElideMiddle
                    width: Math.min(implicitWidth, 270)
                }
            }

            Text {
                y: 24
                text: root.artifactMeta
                color: "#9aa6bc"
                font { family: "Segoe UI Variable"; pixelSize: 12 }
                elide: Text.ElideRight
                width: parent.width
            }

            Row {
                anchors.bottom: parent.bottom
                spacing: 8
                Repeater {
                    model: [
                        { label: "Open", act: "open" },
                        { label: "Show in folder", act: "reveal" }
                    ]
                    Rectangle {
                        required property var modelData
                        width: artBtnText.implicitWidth + 18
                        height: 24
                        radius: 12
                        color: Qt.alpha(root.accent, artMouse.containsMouse ? 0.30 : 0.15)
                        Text {
                            id: artBtnText
                            anchors.centerIn: parent
                            text: parent.modelData.label
                            color: "#eef4ff"
                            font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.Medium }
                        }
                        MouseArea {
                            id: artMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: parent.modelData.act === "open" ? root.openArtifactRequested() : root.revealArtifactRequested()
                        }
                    }
                }
            }
        }

        // Expanded scrollable, selectable full-response companion surface
        Item {
            id: expandedView
            visible: root.expanded && !root.interactive
            x: 54
            y: 12
            width: parent.width - 70
            height: parent.height - 24

            // Subtle context / model strip + inline search bar
            Item {
                id: expHeader
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                height: root.searchOpen ? 28 : (root.contextTag.length > 0 ? 18 : 0)
                visible: height > 0

                Text {
                    visible: !root.searchOpen && root.contextTag.length > 0
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.contextTag
                    color: Qt.lighter(root.accent, 1.25)
                    opacity: 0.78
                    font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.DemiBold; letterSpacing: 0.5 }
                }

                Rectangle {
                    visible: root.searchOpen
                    anchors.fill: parent
                    radius: 8
                    color: "#220c111a"
                    border.width: 1
                    border.color: Qt.alpha(root.accent, 0.35)
                    TextInput {
                        id: searchInput
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 28
                        verticalAlignment: TextInput.AlignVCenter
                        color: "#f2f6fc"
                        font { family: "Segoe UI Variable"; pixelSize: 12 }
                        clip: true
                        onTextChanged: {
                            root.searchQuery = text
                            root.searchUpdated(text)
                        }
                        Keys.onEscapePressed: {
                            root.searchOpen = false
                            searchInput.clear()
                            root.searchQuery = ""
                            root.searchUpdated("")
                        }
                    }
                    Text {
                        visible: searchInput.text.length === 0
                        anchors.left: parent.left
                        anchors.leftMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: "Find in response…"
                        color: "#7e8a9f"
                        font { family: "Segoe UI Variable"; pixelSize: 12 }
                    }
                }
            }

            Flickable {
                id: scroller
                anchors.top: expHeader.bottom
                anchors.topMargin: expHeader.height > 0 ? 6 : 0
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: actionBar.top
                anchors.bottomMargin: 8
                contentWidth: Math.max(100, width - (contentHeight > height ? 14 : 4))
                contentHeight: fullEdit.implicitHeight + 10
                clip: true
                boundsBehavior: Flickable.StopAtBounds

                WheelHandler {
                    onWheel: event => {
                        root.scrollBy(-event.angleDelta.y * 0.55)
                        event.accepted = true
                    }
                }

                TextEdit {
                    id: fullEdit
                    width: scroller.contentWidth
                    text: root.fullHtml.length > 0 ? root.fullHtml : root.formatDisplayMarkdown(root.effectiveFullText)
                    textFormat: root.fullHtml.length > 0 ? TextEdit.RichText : TextEdit.MarkdownText
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    color: "#edf2fa"
                    selectionColor: Qt.alpha(root.accent, 0.35)
                    selectedTextColor: "#ffffff"
                    font { family: "Segoe UI Variable"; pixelSize: 14 }
                    onLinkActivated: link => Qt.openUrlExternally(link)
                    Keys.onUpPressed: root.scrollBy(-40)
                    Keys.onDownPressed: root.scrollBy(40)
                    Keys.onPressed: event => {
                        if (event.key === Qt.Key_PageDown) { root.scrollBy(scroller.height * 0.85); event.accepted = true }
                        else if (event.key === Qt.Key_PageUp) { root.scrollBy(-scroller.height * 0.85); event.accepted = true }
                    }
                    Keys.onEscapePressed: root.collapse()
                }

                // Pure-QML translucent vertical scrollbar (never inherits white Windows native control chrome)
                Item {
                    id: vscrollTrack
                    visible: scroller.contentHeight > scroller.height + 2
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.right: parent.right
                    anchors.rightMargin: 1
                    width: 8

                    Rectangle {
                        id: vscrollThumb
                        readonly property real ratio: Math.min(1.0, scroller.height / Math.max(1, scroller.contentHeight))
                        readonly property real maxTravel: Math.max(1, vscrollTrack.height - height)
                        width: vscrollMouse.containsMouse || vscrollMouse.pressed ? 6 : 4
                        anchors.horizontalCenter: parent.horizontalCenter
                        height: Math.max(24, Math.round(vscrollTrack.height * ratio))
                        y: Math.round((scroller.contentY / Math.max(1, scroller.contentHeight - scroller.height)) * maxTravel)
                        radius: width / 2
                        color: Qt.alpha(root.accent, vscrollMouse.pressed ? 0.78 : vscrollMouse.containsMouse ? 0.56 : 0.34)
                    }

                    MouseArea {
                        id: vscrollMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        property real dragOffset: 0
                        onPressed: mouse => {
                            if (mouse.y >= vscrollThumb.y && mouse.y <= vscrollThumb.y + vscrollThumb.height) {
                                dragOffset = mouse.y - vscrollThumb.y
                            } else {
                                dragOffset = vscrollThumb.height / 2
                                positionChanged(mouse)
                            }
                        }
                        onPositionChanged: mouse => {
                            if (!pressed) return
                            let travel = Math.max(1, vscrollTrack.height - vscrollThumb.height)
                            let frac = Math.max(0, Math.min(1, (mouse.y - dragOffset) / travel))
                            scroller.contentY = frac * Math.max(0, scroller.contentHeight - scroller.height)
                        }
                    }
                }
            }

            Flow {
                id: actionBar
                anchors.bottom: parent.bottom
                anchors.left: parent.left
                anchors.right: parent.right
                spacing: 6
                Repeater {
                    model: {
                        if (root.phase === "thinking" || root.phase === "executing")
                            return [{label: "Stop", act: "stop"}, {label: "Copy", act: "copy"}, {label: "Collapse ↑", act: "collapse"}]
                        let base = []
                        if (root.phase === "speaking")
                            base.push({ label: "Stop", act: "stop" })
                        else
                            base.push({ label: "Read aloud", act: "read" })
                        base.push({ label: "Copy", act: "copy" })
                        if (root.hasCode)
                            base.push({ label: "Copy code", act: "copy_code" })
                        base.push({ label: root.searchOpen ? "Close find" : "Find", act: "find" })
                        base.push({ label: "Save", act: "save" })
                        base.push({ label: "PDF", act: "pdf" })
                        base.push({ label: "Word", act: "docx" })
                        base.push({ label: "Regenerate", act: "regen" })
                        base.push({ label: "Continue", act: "cont" })
                        base.push({ label: "Follow up", act: "follow" })
                        base.push({ label: "Collapse ↑", act: "collapse" })
                        return base
                    }
                    Rectangle {
                        required property var modelData
                        width: actText.implicitWidth + 14
                        height: 22
                        radius: 11
                        color: modelData.act === "stop"
                            ? Qt.alpha("#f36c7e", actMouse.containsMouse ? 0.34 : 0.20)
                            : Qt.alpha(root.accent, actMouse.containsMouse ? 0.30 : 0.14)
                        Text {
                            id: actText
                            anchors.centerIn: parent
                            text: parent.modelData.label
                            color: parent.modelData.act === "stop"
                                ? "#ffd6dc"
                                : (parent.modelData.act === "collapse" ? Qt.lighter(root.accent, 1.4) : "#eef3fb")
                            font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.Medium }
                        }
                        MouseArea {
                            id: actMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                let a = parent.modelData.act
                                if (a === "stop") root.stopRequested()
                                else if (a === "copy") root.copyRequested()
                                else if (a === "copy_code") root.copyCodeRequested()
                                else if (a === "read") root.readAloudRequested()
                                else if (a === "find") {
                                    root.searchOpen = !root.searchOpen
                                    if (root.searchOpen) {
                                        searchInput.forceActiveFocus()
                                    } else {
                                        searchInput.clear()
                                        root.searchQuery = ""
                                        root.searchUpdated("")
                                    }
                                }
                                else if (a === "save") root.saveRequested()
                                else if (a === "pdf") root.exportRequested("pdf")
                                else if (a === "docx") root.exportRequested("docx")
                                else if (a === "regen") root.regenerateRequested()
                                else if (a === "cont") root.continueRequested()
                                else if (a === "follow") root.followUpRequested()
                                else if (a === "collapse") root.collapse()
                            }
                        }
                    }
                }
            }
        }

        // Interactive text entry or voice review transcript display
        Item {
            visible: root.interactive || root.review
            x: 54
            y: 0
            width: parent.width - 68
            height: root.review ? 54 : parent.height

            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: !root.typing
                text: root.overdriveOnline ? "Ask OVERDRIVE..." : "Ask Jarvis…"
                color: "#7f899c"
                font { family: "Segoe UI Variable"; pixelSize: 15 }
            }

            TextInput {
                id: field
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: 26
                clip: true
                enabled: root.interactive || root.review
                focus: root.interactive
                font { family: "Segoe UI Variable"; pixelSize: 15 }
                color: "#f4f7fc"
                selectionColor: Qt.alpha(root.accent, 0.35)
                cursorVisible: activeFocus
                maximumLength: 4000
                onTextEdited: root.editing()
                onAccepted: {
                    let q = text.trim()
                    if (q) {
                        clear()
                        root.review = false
                        root.submitted(q)
                    }
                }
                Keys.onEscapePressed: root.cancel()
            }
        }

        // Low-confidence voice review actions (Confirm / Edit / Retry / Cancel)
        Row {
            x: 54
            y: 56
            spacing: 7
            visible: root.review
            Repeater {
                model: ["Confirm", "Edit", "Retry", "Cancel"]
                Rectangle {
                    required property string modelData
                    width: modelData === "Confirm" ? 78 : 68
                    height: 28
                    radius: 14
                    color: modelData === "Cancel"
                        ? Qt.alpha("#f36c7e", click.containsMouse ? 0.30 : 0.16)
                        : Qt.alpha(root.accent, click.containsMouse ? 0.32 : (modelData === "Confirm" ? 0.24 : 0.14))
                    border.width: modelData === "Confirm" ? 1 : 0
                    border.color: Qt.alpha(root.accent, 0.55)
                    Text {
                        anchors.centerIn: parent
                        text: parent.modelData
                        color: parent.modelData === "Cancel" ? "#ffd6dc" : "#f3f6fb"
                        font { family: "Segoe UI Variable"; pixelSize: 12; weight: Font.Medium }
                    }
                    MouseArea {
                        id: click
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (parent.modelData === "Retry") {
                                root.listenAgain()
                            } else if (parent.modelData === "Edit") {
                                root.focusInput()
                                field.forceActiveFocus()
                                field.selectAll()
                            } else if (parent.modelData === "Cancel") {
                                root.review = false
                                field.clear()
                                root.cancel()
                            } else {
                                field.accepted()
                            }
                        }
                    }
                }
            }
        }

        DropArea {
            anchors.fill: parent
            onDropped: drop => {
                if (drop.hasUrls && drop.urls.length === 1 && root.ready)
                    root.dropped(drop.urls[0].toString())
            }
        }
    }
}
