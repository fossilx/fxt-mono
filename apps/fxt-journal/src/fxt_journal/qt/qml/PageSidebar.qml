import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// The period's table of contents (spec 06): analysis pages, Summary, Reveal (+ its sections).
Rectangle {
    id: bar
    property var view
    property string currentPage
    property bool collapsed: false
    signal pageRequested(string id)
    signal sectionRequested(string id)
    signal collapseToggled()

    readonly property bool revealed: view !== null && view !== undefined && view.phase === "reveal"
    color: theme.c.surface
    clip: true
    Behavior on Layout.preferredWidth { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: theme.c.border }

    function iconFor(p) {
        if (p.kind === "reveal") return bar.revealed ? "eye" : "lock"
        if (p.kind === "summary") return "grid"
        if (p.kind === "other") return "folder"
        return p.visited || p.id === bar.currentPage ? "page-visited" : "page"
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: 8
        anchors.rightMargin: 1
        spacing: 1

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: bar.collapsed ? 6 : 14
            Layout.rightMargin: 6
            Layout.bottomMargin: 4
            AppLabel {
                visible: !bar.collapsed
                text: "PAGES"
                level: "caption"
                font.letterSpacing: 0.8
                Layout.fillWidth: true
            }
            IconButton {
                iconName: bar.collapsed ? "sidebar-open" : "sidebar-close"
                iconSize: 15
                tip: bar.collapsed ? "Show page names" : "Collapse sidebar"
                onClicked: bar.collapseToggled()
            }
        }

        Repeater {
            model: bar.view ? bar.view.pages : []
            delegate: ColumnLayout {
                id: entry
                required property var modelData
                required property int index
                readonly property bool isReveal: modelData.kind === "reveal"
                readonly property bool selectable: !isReveal || bar.revealed
                readonly property bool current: modelData.id === bar.currentPage
                Layout.fillWidth: true
                spacing: 1

                Rectangle {                                   // separator before Summary and Reveal
                    visible: entry.modelData.kind === "summary" || entry.isReveal
                    Layout.fillWidth: true
                    Layout.leftMargin: 12
                    Layout.rightMargin: 12
                    Layout.topMargin: 6
                    Layout.bottomMargin: 6
                    height: 1
                    color: theme.c.border
                }

                AbstractButton {
                    id: btn
                    Layout.fillWidth: true
                    Layout.leftMargin: 6
                    Layout.rightMargin: 6
                    implicitHeight: 32
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    opacity: entry.selectable ? 1 : 0.55
                    background: Rectangle {
                        radius: theme.radius.sm
                        color: entry.current ? theme.c.accentSoft : btn.hovered && entry.selectable ? theme.c.surfaceHover : "transparent"
                    }
                    contentItem: RowLayout {
                        spacing: 8
                        Icon {
                            Layout.leftMargin: bar.collapsed ? 7 : 8
                            name: bar.iconFor(entry.modelData)
                            size: 15
                            color: entry.current ? theme.c.accent : theme.c.textMuted
                        }
                        AppLabel {
                            visible: !bar.collapsed
                            Layout.fillWidth: true
                            text: entry.modelData.title
                            elide: Text.ElideRight
                            color: entry.current ? theme.c.accent : theme.c.text
                            font.weight: entry.current ? Font.DemiBold : Font.Normal
                        }
                        Rectangle {                           // has notes
                            visible: !bar.collapsed && entry.modelData.has_notes
                            width: 6; height: 6; radius: 3
                            color: theme.c.accent
                            Layout.rightMargin: 8
                        }
                        AppLabel {
                            visible: !bar.collapsed && entry.index < 9
                            text: "Alt+" + (entry.index + 1)
                            level: "faint"
                            font.pointSize: theme.fonts.uiSize * 0.75
                            Layout.rightMargin: 6
                        }
                    }
                    ToolTip.visible: hovered && (bar.collapsed || !entry.selectable)
                    ToolTip.delay: 400
                    ToolTip.text: !entry.selectable ? "Available after Reveal (press Reveal on the summary page)"
                                                    : entry.modelData.title
                    onClicked: {
                        if (!entry.selectable) return
                        if (entry.current && entry.isReveal) bar.sectionRequested(bar.view.reveal_sections.length ? bar.view.reveal_sections[0].id : "")
                        bar.pageRequested(entry.modelData.id)
                    }
                }

                // reveal sections, listed under Reveal once revealed
                Repeater {
                    model: entry.isReveal && bar.revealed && !bar.collapsed ? bar.view.reveal_sections : []
                    delegate: AbstractButton {
                        id: secBtn
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.leftMargin: 30
                        Layout.rightMargin: 6
                        implicitHeight: 26
                        hoverEnabled: true
                        focusPolicy: Qt.NoFocus
                        background: Rectangle { radius: theme.radius.sm; color: secBtn.hovered ? theme.c.surfaceHover : "transparent" }
                        contentItem: AppLabel {
                            leftPadding: 8
                            text: secBtn.modelData.title
                            level: "muted"
                            elide: Text.ElideRight
                        }
                        onClicked: {
                            if (bar.currentPage !== "reveal") bar.pageRequested("reveal")
                            Qt.callLater(() => bar.sectionRequested(secBtn.modelData.id))
                        }
                    }
                }
            }
        }
        Item { Layout.fillHeight: true }
    }
}
