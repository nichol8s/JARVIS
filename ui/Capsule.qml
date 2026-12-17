import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string phase: "dormant"
    property string detail: ""
    property string fullText: ""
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
            return minimal ? "" : "Thinking"
        if ((phase === "activating" || phase === "listening") && detail === "Starting microphone…")
            return ""
        return detail
    }

    property string effectiveFullText: fullText.length > 0 ? fullText : displayDetail
    property bool isLongResponse: (label.truncated || effectiveFullText.length > 220 || effectiveFullText.split("\n").length > 3) && ["success", "speaking"].includes(phase) && !interactive

    property bool compactCore: !interactive && !review && !expanded && !hasArtifact && (
        phase === "activating"
        || phase === "deactivating"
        || ((phase === "listening" || phase === "transcribing") && displayDetail === "")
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
        if (isLongResponse)
            return Qt.rect(Math.round(frame.x + detailsPill.x), Math.round(frame.y + detailsPill.y), Math.round(detailsPill.width), Math.round(detailsPill.height))
        return Qt.rect(0, 0, 0, 0)
    }

    signal submitted(string query)
    signal inputRequested()
    signal cancel()
    signal editing()
    signal listenAgain()
    signal expand()
    signal collapse()
    signal copyRequested()
    signal readAloudRequested()
    signal saveRequested()
    signal exportRequested(string fmt)
    signal openArtifactRequested()
    signal revealArtifactRequested()
    signal dropped(string path)

    function reset() {
        review = false
        expanded = false
        fullText = ""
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
        let minW = hasBadge ? 148 : 112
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
        let detailsH = isLongResponse ? 28 : 0
        return Math.max(coreDiameter, Math.min(152, 26 + badgeH + textH + detailsH))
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

    // Subtle soft shadow behind glass (feathered, never boxy)
    Repeater {
        model: 3
        Rectangle {
            required property int index
            x: Math.round(frame.x - (index + 1) * 2.5)
            y: Math.round(frame.y + 2 + index * 1.4)
            width: Math.round(frame.width + (index + 1) * 5)
            height: Math.round(frame.height + (index + 1) * 5)
            radius: frame.radius + (index + 1) * 2.5
            color: Qt.rgba(0, 0, 0, 0.14 - index * 0.04)
            opacity: root.opacity
        }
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
            opacity: 0.78 + 0.22 * root.glow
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
            y: root.hasBadge ? 27 : (lineCount <= 1 ? Math.round((parent.height - contentHeight) / 2) : 12)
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

        // Subtle "More ↓" continuation affordance when full answer exceeds compact surface
        Rectangle {
            id: detailsPill
            Accessible.role: Accessible.Button
            Accessible.name: "Show full response"
            Accessible.onPressAction: root.expand()
            visible: root.isLongResponse && !root.expanded && !root.hasArtifact
            x: parent.width - width - 16
            y: parent.height - height - 7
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
            y: 14
            width: parent.width - 70
            height: parent.height - 28

            Flickable {
                id: scroller
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: actionBar.top
                anchors.bottomMargin: 10
                contentWidth: width - 8
                contentHeight: fullEdit.implicitHeight + 8
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                TextEdit {
                    id: fullEdit
                    width: scroller.contentWidth
                    text: root.effectiveFullText
                    textFormat: TextEdit.MarkdownText
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    color: "#edf2fa"
                    selectionColor: Qt.alpha(root.accent, 0.35)
                    selectedTextColor: "#ffffff"
                    font { family: "Segoe UI Variable"; pixelSize: 14 }
                    Keys.onUpPressed: scroller.contentY = Math.max(0, scroller.contentY - 40)
                    Keys.onDownPressed: scroller.contentY = Math.min(Math.max(0, scroller.contentHeight - scroller.height), scroller.contentY + 40)
                    Keys.onEscapePressed: root.collapse()
                }
            }

            Row {
                id: actionBar
                anchors.bottom: parent.bottom
                anchors.left: parent.left
                spacing: 6
                Repeater {
                    model: [
                        { label: "Copy", act: "copy" },
                        { label: "Read aloud", act: "read" },
                        { label: "Save", act: "save" },
                        { label: "Export PDF", act: "pdf" },
                        { label: "Export Word", act: "docx" },
                        { label: "Collapse ↑", act: "collapse" }
                    ]
                    Rectangle {
                        required property var modelData
                        width: actText.implicitWidth + 16
                        height: 24
                        radius: 12
                        color: Qt.alpha(root.accent, actMouse.containsMouse ? 0.30 : 0.14)
                        Text {
                            id: actText
                            anchors.centerIn: parent
                            text: parent.modelData.label
                            color: parent.modelData.act === "collapse" ? Qt.lighter(root.accent, 1.4) : "#eef3fb"
                            font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.Medium }
                        }
                        MouseArea {
                            id: actMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                let a = parent.modelData.act
                                if (a === "copy") root.copyRequested()
                                else if (a === "read") root.readAloudRequested()
                                else if (a === "save") root.saveRequested()
                                else if (a === "pdf") root.exportRequested("pdf")
                                else if (a === "docx") root.exportRequested("docx")
                                else if (a === "collapse") root.collapse()
                            }
                        }
                    }
                }
            }
        }

        // Interactive text entry (ONLY active in explicit Interactive Input Mode)
        Item {
            visible: root.interactive
            x: 54
            y: 0
            width: parent.width - 68
            height: root.review ? 54 : parent.height

            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: !root.typing
                text: "Ask Jarvis…"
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
                enabled: root.interactive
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

        // Low-confidence voice review actions (Confirm / Retry)
        Row {
            x: 54
            y: 56
            spacing: 8
            visible: root.review
            Repeater {
                model: ["Confirm", "Retry"]
                Rectangle {
                    required property string modelData
                    width: 82; height: 28; radius: 14
                    color: Qt.alpha(root.accent, click.containsMouse ? 0.30 : 0.16)
                    Text {
                        anchors.centerIn: parent
                        text: parent.modelData
                        color: "#f3f6fb"
                        font { family: "Segoe UI Variable"; pixelSize: 12; weight: Font.Medium }
                    }
                    MouseArea {
                        id: click
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: if (parent.modelData === "Retry") root.listenAgain(); else field.accepted()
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
