import QtQuick

Item {
    id: root
    property string appName: ""
    property string contextKind: "writing" // "writing" | "code" | "terminal"
    property string language: ""
    property string selectedSnippet: ""
    property string statusText: ""
    property string resultText: ""
    property string diffText: ""
    property bool busy: false
    property bool previewMode: false
    property bool canReplace: false
    property bool canUndo: false
    property color accent: "#64dce6"
    property color secondary: "#416ef8"
    property int selectedIndex: 0
    property var actions: []

    signal actionSelected(string key)
    signal replaceClicked()
    signal copyClicked()
    signal undoClicked()
    signal openInJarvisClicked()
    signal closed()

    function resetMenu() {
        previewMode = false
        busy = false
        statusText = ""
        resultText = ""
        diffText = ""
        selectedIndex = 0
        focusCatcher.forceActiveFocus()
    }

    Rectangle {
        id: card
        anchors.fill: parent
        anchors.margins: 6
        radius: 16
        color: "#ee111622"
        border.width: 1
        border.color: Qt.alpha(root.accent, 0.24)

        // Subtle upper specular highlight
        Rectangle {
            x: 18; y: 1
            width: parent.width - 36; height: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "#00ffffff" }
                GradientStop { position: 0.35; color: "#36ffffff" }
                GradientStop { position: 1.0; color: "#00ffffff" }
            }
        }

        Item {
            id: focusCatcher
            anchors.fill: parent
            focus: true
            Keys.onEscapePressed: {
                if (root.previewMode) root.previewMode = false
                else root.closed()
            }
            Keys.onUpPressed: {
                if (!root.previewMode && root.actions.length > 0)
                    root.selectedIndex = (root.selectedIndex - 1 + root.actions.length) % root.actions.length
            }
            Keys.onDownPressed: {
                if (!root.previewMode && root.actions.length > 0)
                    root.selectedIndex = (root.selectedIndex + 1) % root.actions.length
            }
            Keys.onReturnPressed: {
                if (!root.previewMode && root.actions.length > 0)
                    root.actionSelected(root.actions[root.selectedIndex].key)
            }
        }

        // Header bar
        Item {
            id: header
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: 12
            height: 24

            Row {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                Rectangle {
                    width: 8; height: 8; radius: 4
                    anchors.verticalCenter: parent.verticalCenter
                    color: root.accent
                }
                Text {
                    text: {
                        let tag = root.contextKind === "terminal" ? "Terminal Copilot" : (root.contextKind === "code" ? ("Code Copilot" + (root.language ? " · " + root.language : "")) : "Writing Copilot")
                        return root.appName ? tag + " · " + root.appName : tag
                    }
                    color: "#e6edf9"
                    font { family: "Segoe UI Variable"; pixelSize: 12; weight: Font.DemiBold }
                }
            }

            Rectangle {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: 22; height: 22; radius: 11
                color: closeMouse.containsMouse ? "#33ffffff" : "transparent"
                Text {
                    anchors.centerIn: parent
                    text: "×"
                    color: "#9aa8be"
                    font { family: "Segoe UI Variable"; pixelSize: 14 }
                }
                MouseArea {
                    id: closeMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.closed()
                }
            }
        }

        // Selection preview line
        Text {
            id: snippetLabel
            anchors.top: header.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            anchors.topMargin: 2
            text: root.selectedSnippet.length > 0 ? root.selectedSnippet : "No text selected — copy text or select in target window."
            color: "#8b98ae"
            elide: Text.ElideRight
            maximumLineCount: 1
            font { family: "Segoe UI Variable"; pixelSize: 11 }
        }

        // Action grid / list when not in preview mode
        Flickable {
            id: actionList
            visible: !root.previewMode
            anchors.top: snippetLabel.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 10
            anchors.topMargin: 8
            clip: true
            contentHeight: actionCol.implicitHeight

            Column {
                id: actionCol
                width: actionList.width
                spacing: 4
                Repeater {
                    model: root.actions
                    Rectangle {
                        required property var modelData
                        required property int index
                        width: actionCol.width
                        height: 30
                        radius: 8
                        color: (index === root.selectedIndex || rowMouse.containsMouse)
                            ? Qt.alpha(root.accent, 0.22)
                            : "#12ffffff"
                        Text {
                            anchors.left: parent.left
                            anchors.leftMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            text: parent.modelData.label
                            color: "#eef3fc"
                            font { family: "Segoe UI Variable"; pixelSize: 13; weight: Font.Normal }
                        }
                        Text {
                            anchors.right: parent.right
                            anchors.rightMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            text: parent.modelData.hint || ""
                            color: "#7f8da3"
                            font { family: "Segoe UI Variable"; pixelSize: 10 }
                        }
                        MouseArea {
                            id: rowMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onEntered: root.selectedIndex = index
                            onClicked: root.actionSelected(parent.modelData.key)
                        }
                    }
                }
            }
        }

        // Suggestion / Diff preview pane
        Item {
            visible: root.previewMode
            anchors.top: snippetLabel.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 10
            anchors.topMargin: 8

            Text {
                id: statusBanner
                visible: root.statusText.length > 0
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                text: root.statusText
                color: Qt.lighter(root.accent, 1.3)
                font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.DemiBold }
            }

            Flickable {
                id: resScroll
                anchors.top: statusBanner.visible ? statusBanner.bottom : parent.top
                anchors.topMargin: statusBanner.visible ? 6 : 0
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: previewButtons.top
                anchors.bottomMargin: 8
                clip: true
                contentWidth: width - 8
                contentHeight: resEdit.implicitHeight + 8

                TextEdit {
                    id: resEdit
                    width: resScroll.contentWidth
                    text: root.busy ? "Analyzing…" : (root.diffText.length > 0 && root.resultText.length === 0 ? root.diffText : root.resultText)
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    color: "#f0f4fc"
                    selectionColor: Qt.alpha(root.accent, 0.35)
                    font { family: root.contextKind === "code" || root.contextKind === "terminal" ? "Consolas" : "Segoe UI Variable"; pixelSize: 13 }
                }
            }

            Flow {
                id: previewButtons
                anchors.bottom: parent.bottom
                anchors.left: parent.left
                anchors.right: parent.right
                spacing: 6
                Repeater {
                    model: {
                        let items = []
                        if (!root.busy && root.canReplace)
                            items.push({ label: "Accept / Replace", act: "replace" })
                        if (!root.busy && root.resultText.length > 0)
                            items.push({ label: "Copy", act: "copy" })
                        if (root.canUndo)
                            items.push({ label: "Undo", act: "undo" })
                        items.push({ label: "Open in JARVIS", act: "jarvis" })
                        items.push({ label: "Back", act: "back" })
                        return items
                    }
                    Rectangle {
                        required property var modelData
                        width: pbText.implicitWidth + 16
                        height: 24
                        radius: 11
                        color: modelData.act === "replace"
                            ? Qt.alpha(root.accent, pbMouse.containsMouse ? 0.36 : 0.24)
                            : Qt.alpha(root.accent, pbMouse.containsMouse ? 0.24 : 0.12)
                        Text {
                            id: pbText
                            anchors.centerIn: parent
                            text: parent.modelData.label
                            color: "#f2f6fc"
                            font { family: "Segoe UI Variable"; pixelSize: 11; weight: Font.Medium }
                        }
                        MouseArea {
                            id: pbMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                let a = parent.modelData.act
                                if (a === "replace") root.replaceClicked()
                                else if (a === "copy") root.copyClicked()
                                else if (a === "undo") root.undoClicked()
                                else if (a === "jarvis") root.openInJarvisClicked()
                                else if (a === "back") root.previewMode = false
                            }
                        }
                    }
                }
            }
        }
    }
}
