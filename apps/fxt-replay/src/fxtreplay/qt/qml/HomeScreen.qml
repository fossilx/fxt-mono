import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

Item {
    id: root
    function newSession() { newDialog.start() }
    function changeSymbols(slug) { symbolsDialog.start(slug) }

    Flickable {
        anchors.fill: parent
        contentHeight: page.implicitHeight + 64
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}

        ColumnLayout {
            id: page
            x: Math.max(32, (parent.width - width) / 2)
            y: 32
            width: Math.min(980, root.width - 64)
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                AppLabel { text: "Sessions"; level: "title"; Layout.fillWidth: true }
                AppButton { objectName: "newSession"; text: "New session"; primary: true; onClicked: root.newSession() }
            }
            AppLabel {
                visible: home.sessions.length === 0
                level: "muted"
                text: "No sessions yet. A session replays a period of history with its own account and trades."
            }
            Repeater {
                model: home.sessions
                Rectangle {
                    id: row
                    required property var modelData
                    readonly property bool usable: modelData.problem === ""
                    Layout.fillWidth: true
                    implicitHeight: 72
                    radius: theme.radius.md
                    color: hover.hovered ? theme.c.surfaceHover : theme.c.surface
                    border.color: theme.c.border
                    HoverHandler { id: hover; cursorShape: row.usable ? Qt.PointingHandCursor : Qt.ArrowCursor }
                    TapHandler { enabled: row.usable; onTapped: home.askToOpen(row.modelData.slug) }

                    RowLayout {
                        anchors { fill: parent; leftMargin: 16; rightMargin: 10 }
                        spacing: 16
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.preferredWidth: 3
                            spacing: 3
                            AppLabel { text: row.modelData.name; font.weight: Font.DemiBold; Layout.fillWidth: true }
                            NotedLabel {
                                Layout.fillWidth: true
                                level: "caption"
                                color: row.usable ? theme.c.textMuted : theme.c.negative
                                prefix: row.usable ? row.modelData.symbols + "   ·   " : row.modelData.problem
                                parts: row.usable ? row.modelData.sources : []
                            }
                        }
                        ColumnLayout {
                            visible: row.usable
                            Layout.fillWidth: true
                            Layout.preferredWidth: 2
                            spacing: 6
                            AppLabel { text: row.modelData.range; level: "caption"; Layout.fillWidth: true }
                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 4
                                radius: 2
                                color: theme.c.surfaceAlt
                                Rectangle { width: parent.width * row.modelData.progress; height: 4; radius: 2; color: theme.c.accent }
                            }
                            AppLabel { text: "Now at " + row.modelData.clock; level: "caption"; Layout.fillWidth: true }
                        }
                        IconButton {
                            objectName: "symbols-" + row.modelData.slug
                            visible: row.usable
                            iconName: "chart-row"
                            tip: "Reference symbols"
                            onClicked: root.changeSymbols(row.modelData.slug)
                        }
                        IconButton {
                            visible: row.usable
                            iconName: "copy"
                            tip: "Duplicate"
                            onClicked: copyDialog.start(row.modelData)
                        }
                        IconButton {
                            iconName: "trash"
                            tip: "Delete"
                            onClicked: {
                                deleteDialog.slug = row.modelData.slug
                                deleteDialog.text = "“" + row.modelData.name + "” and all its trades and notes will be deleted. This can't be undone."
                                deleteDialog.open()
                            }
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 28
                AppLabel { text: "Sources"; level: "heading"; Layout.fillWidth: true }
                AppButton { text: "Plugins folder"; subtle: true; onClicked: home.openPluginsFolder() }
                AppButton { objectName: "newSource"; text: "Add source"; onClicked: sourceDialog.start(null) }
            }
            Repeater {
                model: home.plugins
                AppLabel {
                    required property var modelData
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "caption"
                    color: modelData.works ? theme.c.textMuted : theme.c.warning
                    text: modelData.text
                }
            }
            Repeater {
                model: home.sources
                Rectangle {
                    id: src
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 48
                    radius: theme.radius.md
                    color: theme.c.surface
                    border.color: theme.c.border
                    RowLayout {
                        anchors { fill: parent; leftMargin: 16; rightMargin: 10 }
                        spacing: 10
                        NotedLabel { objectName: "source " + src.modelData.name; parts: [{ text: src.modelData.name, note: src.modelData.origin }]; font.weight: Font.DemiBold }
                        AppLabel { text: src.modelData.typeName === src.modelData.name ? "" : src.modelData.typeName; level: "caption"; Layout.fillWidth: true }
                        IconButton { objectName: "edit " + src.modelData.name; iconName: "pencil"; tip: "Edit"; onClicked: sourceDialog.start(src.modelData) }
                        IconButton {
                            iconName: "trash"
                            tip: "Remove"
                            onClicked: {
                                removeDialog.source = src.modelData.id
                                removeDialog.text = "“" + src.modelData.name + "” will leave this list. Its data isn't touched, and sessions that use it keep working."
                                removeDialog.open()
                            }
                        }
                    }
                }
            }
        }
    }

    NewSessionDialog { id: newDialog; objectName: "newSessionDialog" }
    SymbolsDialog { id: symbolsDialog; objectName: "symbolsDialog" }
    SourceDialog { id: sourceDialog; objectName: "sourceDialog" }
    ConfirmDialog {
        id: deleteDialog
        property string slug
        objectName: "deleteDialog"
        title: "Delete session?"
        yes: "Delete"
        danger: true
        onAccepted: home.deleteSession(slug)
    }
    ConfirmDialog {
        id: removeDialog
        property string source
        title: "Remove source?"
        yes: "Remove"
        danger: true
        onAccepted: home.removeSource(source)
    }
    ConfirmDialog {
        id: changedDialog
        property string slug
        objectName: "changedDialog"
        title: "A source's settings changed"
        text: "This session was made with other settings than its sources have now. Prices may differ from the ones your trades were made at."
        no: "Keep the session's settings"
        yes: "Use the new ones"
        onAccepted: home.openSession(slug, true)
        onRefused: home.openSession(slug, false)
    }
    Connections {
        target: home
        function onSourceChanged(slug) { changedDialog.slug = slug; changedDialog.open() }
    }

    Modal {
        id: copyDialog
        property string slug
        property string problem: ""
        function start(session) { slug = session.slug; copyName.text = session.name + " copy"; problem = ""; keep.checked = false; open() }
        title: "Duplicate session"
        width: Math.min(460, parent ? parent.width - 80 : 460)
        Field { label: "Name"; AppTextField { id: copyName; Layout.fillWidth: true } }
        AppSwitch { id: keep; text: checked ? "With its trades, where it stands now" : "Start over, without trades" }
        AppLabel { visible: text !== ""; text: copyDialog.problem; color: theme.c.negative; Layout.fillWidth: true; wrapMode: Text.Wrap }
        footer: [
            Item { Layout.fillWidth: true },
            AppButton { text: "Cancel"; subtle: true; onClicked: copyDialog.close() },
            AppButton {
                text: "Duplicate"
                primary: true
                onClicked: {
                    copyDialog.problem = home.duplicateSession(copyDialog.slug, copyName.text, keep.checked)
                    if (!copyDialog.problem) copyDialog.close()
                }
            }
        ]
    }
}
