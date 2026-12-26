import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// The session's address bar (spec 07): back/forward, the editable address with completions,
// highlight clear, bookmark star, copy, and the bookmarks menu.
Rectangle {
    id: bar
    property string address: ""
    property bool canBack: false
    property bool canForward: false
    property bool bookmarked: false
    property int highlightCount: 0
    property var bookmarks: []                 // BookmarkInfo dicts
    signal go(string text)
    signal back()
    signal forward()
    signal copyAddress()
    signal bookmarkClicked()
    signal clearHighlights()
    signal openBookmark(string address)
    signal removeBookmark(int id)

    function focusField() { field.forceActiveFocus(); field.selectAll() }
    readonly property bool editing: field.activeFocus

    implicitHeight: 42
    color: theme.c.surface
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.c.border }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 12
        spacing: 4

        IconButton {
            iconName: "chevron-left"
            tip: "Back (Alt+←)"
            enabled: bar.canBack
            opacity: enabled ? 1 : 0.35
            onClicked: bar.back()
        }
        IconButton {
            iconName: "chevron-right"
            tip: "Forward (Alt+→)"
            enabled: bar.canForward
            opacity: enabled ? 1 : 0.35
            onClicked: bar.forward()
        }

        // ---- the field
        Rectangle {
            id: box
            Layout.fillWidth: true
            Layout.maximumWidth: 980
            Layout.leftMargin: 4
            implicitHeight: 30
            radius: height / 2
            color: field.activeFocus ? theme.c.bg : theme.c.surfaceAlt
            border.color: field.activeFocus ? theme.c.accent : (boxHover.hovered ? theme.c.borderStrong : theme.c.border)
            HoverHandler { id: boxHover; cursorShape: Qt.IBeamCursor }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 4
                spacing: 6
                Icon { name: "link"; size: 13; color: theme.c.textFaint }
                TextInput {
                    id: field
                    objectName: "addressField"
                    Layout.fillWidth: true
                    clip: true
                    color: theme.c.text
                    selectionColor: theme.c.accentSoft
                    selectedTextColor: theme.c.text
                    font.family: theme.fonts.mono
                    font.pointSize: theme.fonts.monoSize * 0.95
                    selectByMouse: true
                    verticalAlignment: TextInput.AlignVCenter
                    text: bar.address
                    // while not editing, follow the current address
                    Connections {
                        target: bar
                        function onAddressChanged() { if (!field.activeFocus) field.text = bar.address }
                    }
                    onActiveFocusChanged: {
                        if (activeFocus) { Qt.callLater(selectAll); completions.refresh() }
                        else { text = bar.address; completionsPopup.close() }
                    }
                    onTextEdited: completionTimer.restart()
                    Keys.onReturnPressed: accept()
                    Keys.onEnterPressed: accept()
                    Keys.onEscapePressed: { text = bar.address; completionsPopup.close(); focus = false }
                    Keys.onDownPressed: completions.move(1)
                    Keys.onUpPressed: completions.move(-1)
                    Keys.onTabPressed: {                       // take the selected completion into the field
                        const c = completions.current()
                        if (c) { text = c.address; completionTimer.restart() }
                    }
                    function accept() {
                        const c = completionsPopup.opened ? completions.current() : null
                        const target = c && completions.index >= 0 ? c.address : text
                        completionsPopup.close()
                        focus = false
                        bar.go(target)
                    }
                }
                // highlights chip: shows how many and clears them
                AbstractButton {
                    id: hlChip
                    visible: bar.highlightCount > 0 && !field.activeFocus
                    implicitHeight: 22
                    implicitWidth: hlRow.implicitWidth + 14
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    onClicked: bar.clearHighlights()
                    background: Rectangle { radius: height / 2; color: hlChip.hovered ? theme.c.surfaceHover : theme.c.accentSoft }
                    contentItem: Row {
                        id: hlRow
                        spacing: 4
                        leftPadding: 7
                        AppLabel {
                            text: bar.highlightCount + (bar.highlightCount === 1 ? " highlight" : " highlights")
                            level: "caption"; color: theme.c.accent
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Icon { name: "close"; size: 11; color: theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
                    }
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: "Clear highlights (Esc)"
                }
                IconButton {
                    iconName: "star"
                    iconSize: 15
                    implicitWidth: 26; implicitHeight: 26
                    iconColor: bar.bookmarked ? theme.c.warning : (hovered ? theme.c.text : theme.c.textMuted)
                    tip: bar.bookmarked ? "Bookmarked (click to edit)" : "Bookmark this address"
                    onClicked: bar.bookmarkClicked()
                    Icon { anchors.centerIn: parent; visible: bar.bookmarked; name: "star"; size: 15; filled: true; color: theme.c.warning }
                }
                IconButton {
                    iconName: "copy"
                    iconSize: 15
                    implicitWidth: 26; implicitHeight: 26
                    tip: "Copy address"
                    onClicked: bar.copyAddress()
                }
            }

            // ---- completions
            Timer { id: completionTimer; interval: 120; onTriggered: completions.refresh() }
            Popup {
                id: completionsPopup
                y: box.height + 4
                width: box.width
                padding: 4
                closePolicy: Popup.CloseOnPressOutsideParent
                background: Rectangle { radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
                contentItem: ListView {
                    id: completions
                    property int index: -1
                    implicitHeight: Math.min(contentHeight, 340)
                    clip: true
                    model: []
                    currentIndex: index
                    function refresh() {
                        const r = JSON.parse(session.addressCompletions(field.text === bar.address ? "" : field.text))
                        model = r.ok ? r.data : []
                        index = -1
                        if (field.activeFocus && model.length && field.text !== bar.address) completionsPopup.open()
                        else completionsPopup.close()
                    }
                    function move(d) {
                        if (!completionsPopup.opened) { refresh(); return }
                        index = Math.max(-1, Math.min(model.length - 1, index + d))
                    }
                    function current() { return index >= 0 ? model[index] : (model.length ? model[0] : null) }
                    delegate: AbstractButton {
                        id: comp
                        required property var modelData
                        required property int index
                        width: ListView.view.width
                        implicitHeight: compCol.implicitHeight + 10
                        hoverEnabled: true
                        focusPolicy: Qt.NoFocus
                        onClicked: { completionsPopup.close(); field.focus = false; bar.go(modelData.address) }
                        background: Rectangle {
                            radius: theme.radius.sm
                            color: comp.index === completions.index || comp.hovered ? theme.c.surfaceHover : "transparent"
                        }
                        contentItem: ColumnLayout {
                            id: compCol
                            spacing: 1
                            AppLabel { Layout.leftMargin: 8; text: comp.modelData.title; elide: Text.ElideRight; Layout.fillWidth: true }
                            AppLabel {
                                Layout.leftMargin: 8
                                Layout.fillWidth: true
                                text: comp.modelData.address
                                elide: Text.ElideMiddle
                                level: "caption"
                                font.family: theme.fonts.mono
                            }
                        }
                    }
                }
            }
        }

        Item { Layout.fillWidth: true; Layout.maximumWidth: 0 }

        // ---- bookmarks menu
        AbstractButton {
            id: bmButton
            visible: bar.bookmarks.length > 0
            implicitHeight: 30
            implicitWidth: bmRow.implicitWidth + 16
            Layout.leftMargin: 6
            hoverEnabled: true
            focusPolicy: Qt.NoFocus
            onClicked: bookmarksMenu.open()
            background: Rectangle { radius: theme.radius.md; color: bmButton.hovered ? theme.c.surfaceHover : "transparent" }
            contentItem: Row {
                id: bmRow
                spacing: 6
                leftPadding: 8
                Icon { name: "star"; size: 14; filled: true; color: theme.c.warning; anchors.verticalCenter: parent.verticalCenter }
                AppLabel { text: bar.bookmarks.length; anchors.verticalCenter: parent.verticalCenter }
                Icon { name: "chevron-down"; size: 12; anchors.verticalCenter: parent.verticalCenter }
            }
            ToolTip.visible: hovered
            ToolTip.delay: 600
            ToolTip.text: "Bookmarks"
            Popup {
                id: bookmarksMenu
                y: parent.height + 4
                x: parent.width - width
                width: 420
                padding: 4
                background: Rectangle { radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
                contentItem: ListView {
                    implicitHeight: Math.min(contentHeight, 420)
                    clip: true
                    model: bar.bookmarks
                    delegate: AbstractButton {
                        id: bm
                        required property var modelData
                        width: ListView.view.width
                        implicitHeight: bmCol.implicitHeight + 12
                        hoverEnabled: true
                        onClicked: { bookmarksMenu.close(); bar.openBookmark(modelData.address) }
                        background: Rectangle { radius: theme.radius.sm; color: bm.hovered ? theme.c.surfaceHover : "transparent" }
                        contentItem: RowLayout {
                            spacing: 4
                            ColumnLayout {
                                id: bmCol
                                Layout.fillWidth: true
                                spacing: 1
                                AppLabel {
                                    Layout.leftMargin: 8
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                    text: (bm.modelData.label || bm.modelData.period_label) + "   ·   " + bm.modelData.position
                                }
                                AppLabel {
                                    Layout.leftMargin: 8
                                    Layout.fillWidth: true
                                    elide: Text.ElideMiddle
                                    text: bm.modelData.address
                                    level: "caption"
                                    font.family: theme.fonts.mono
                                }
                            }
                            IconButton {
                                visible: bm.hovered
                                iconName: "trash"
                                iconSize: 13
                                implicitWidth: 24; implicitHeight: 24
                                tip: "Remove bookmark"
                                onClicked: bar.removeBookmark(bm.modelData.id)
                            }
                        }
                    }
                }
            }
        }
    }
}
