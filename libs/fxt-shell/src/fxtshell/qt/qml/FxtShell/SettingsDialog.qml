import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// VS Code-style settings: search, a sidebar of sections and one scrolling list of generated rows.
// The shell's own sections come first, then the app's.
Modal {
    id: dlg
    title: "Settings"
    width: Math.min(900, parent ? parent.width - 80 : 900)

    property string query: ""
    property string currentId: ""
    readonly property var all: prefs.sections
    readonly property string q: query.trim().toLowerCase()

    function visibleFields(section) {
        return section.fields.filter(f => !q
            || [section.title, f.title, f.group, f.description, f.key].join(" ").toLowerCase().indexOf(q) >= 0)
    }
    // Sections to show, by id. Kept stable while values change, so editing never rebuilds the rows.
    readonly property string shownIds: {
        const ids = all.filter(s => visibleFields(s).length > 0).map(s => s.id)
        if (!q || "about version license".indexOf(q) >= 0) ids.push("about")
        return JSON.stringify(ids)
    }
    readonly property var entries: JSON.parse(shownIds)
    readonly property int matchCount: all.reduce((n, s) => n + visibleFields(s).length, 0)
    function sectionTitle(id) {
        const s = all.find(s => s.id === id)
        return s ? s.title : "About"
    }

    property var sectionItems: ({})
    function scrollTo(id) {
        const item = sectionItems[id]
        if (!item) return
        currentId = id
        pane.contentY = Math.max(0, Math.min(item.y, pane.contentHeight - pane.height))
    }
    function trackScroll() {
        // at the end of the list the last sections can't reach the top: keep an explicit choice
        const cur = sectionItems[currentId]
        if (pane.atYEnd && cur && cur.y >= pane.contentY - 4) return
        let best = ""
        for (const id of entries) {
            const it = sectionItems[id]
            if (it && it.y <= pane.contentY + 24) best = id
        }
        currentId = best || (entries.length ? entries[0] : "")
    }

    onOpened: { trackScroll(); search.forceActiveFocus() }
    onQueryChanged: pane.contentY = 0

    Item {
        Layout.fillWidth: true
        implicitHeight: Math.min(600, (dlg.parent ? dlg.parent.height : 800) - 210)

        ColumnLayout {
            anchors.fill: parent
            spacing: 14

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                AppTextField {
                    id: search
                    Layout.fillWidth: true
                    leftPadding: 32
                    placeholderText: "Search settings"
                    text: dlg.query
                    onTextEdited: dlg.query = text
                    Keys.onEscapePressed: ev => { if (text) { dlg.query = ""; ev.accepted = true } else ev.accepted = false }
                    Icon { name: "search"; size: 14; x: 10; anchors.verticalCenter: parent.verticalCenter }
                }
                AppLabel {
                    visible: dlg.q !== ""
                    text: dlg.matchCount + (dlg.matchCount === 1 ? " setting" : " settings")
                    level: "caption"
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 14

                ListView {
                    Layout.preferredWidth: 170
                    Layout.fillHeight: true
                    clip: true
                    model: dlg.entries
                    boundsBehavior: Flickable.StopAtBounds
                    delegate: AbstractButton {
                        id: entry
                        required property string modelData
                        readonly property bool current: dlg.currentId === modelData
                        width: ListView.view.width
                        implicitHeight: 28
                        hoverEnabled: true
                        onClicked: dlg.scrollTo(modelData)
                        contentItem: AppLabel {
                            leftPadding: 10
                            text: dlg.sectionTitle(entry.modelData)
                            verticalAlignment: Text.AlignVCenter
                            color: entry.current ? theme.c.text : theme.c.textMuted
                            font.weight: entry.current ? Font.DemiBold : Font.Normal
                        }
                        background: Rectangle {
                            radius: theme.radius.sm
                            color: entry.current ? theme.c.accentSoft : entry.hovered ? theme.c.surfaceHover : "transparent"
                        }
                    }
                }

                Flickable {
                    id: pane
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentHeight: list.implicitHeight + 40
                    boundsBehavior: Flickable.StopAtBounds
                    onContentYChanged: dlg.trackScroll()
                    ScrollBar.vertical: ScrollBar {
                        id: vbar
                        width: 10
                        padding: 2
                        policy: pane.contentHeight > pane.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                        contentItem: Rectangle {
                            implicitWidth: 6; radius: 3
                            color: vbar.pressed ? theme.c.accent : vbar.hovered ? theme.c.textMuted : theme.c.borderStrong
                        }
                    }

                    ColumnLayout {
                        id: list
                        width: pane.width - 16
                        spacing: 2

                        AppLabel {
                            visible: dlg.entries.length === 0
                            Layout.topMargin: 30
                            Layout.alignment: Qt.AlignHCenter
                            level: "muted"
                            text: "No settings match “" + dlg.query + "”"
                        }

                        Repeater {
                            model: dlg.entries
                            delegate: ColumnLayout {
                                id: sec
                                required property string modelData
                                readonly property var section: dlg.all.find(s => s.id === modelData) || null
                                Layout.fillWidth: true
                                spacing: 2
                                Component.onCompleted: dlg.sectionItems[modelData] = sec
                                Component.onDestruction: if (dlg.sectionItems[modelData] === sec) delete dlg.sectionItems[modelData]

                                AppLabel {
                                    Layout.topMargin: 14
                                    text: dlg.sectionTitle(sec.modelData)
                                    level: "heading"
                                }
                                AppLabel {
                                    visible: text !== ""
                                    Layout.fillWidth: true
                                    wrapMode: Text.Wrap
                                    level: "muted"
                                    text: sec.section ? sec.section.description : ""
                                }
                                Repeater {
                                    model: sec.section ? sec.section.problems : []
                                    delegate: AppLabel {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        wrapMode: Text.Wrap
                                        level: "caption"
                                        color: theme.c.warning
                                        text: "Ignored a saved value: " + modelData
                                    }
                                }
                                Repeater {
                                    // a count, not the fields themselves: rows keep focus while values change
                                    model: sec.section ? dlg.visibleFields(sec.section).length : 0
                                    delegate: SettingField {
                                        required property int index
                                        section: sec.section
                                        field: dlg.visibleFields(sec.section)[index] || sec.section.fields[0]
                                        onRestartNeeded: restartPrompt.open()
                                    }
                                }
                                Loader {
                                    Layout.fillWidth: true
                                    active: sec.modelData === "appearance"
                                    visible: active
                                    sourceComponent: appearanceExtras
                                }
                                AppLabel {
                                    visible: sec.modelData === "about"
                                    Layout.fillWidth: true
                                    wrapMode: Text.Wrap
                                    level: "muted"
                                    text: app.name + " " + app.version
                                          + "\nFonts: Inter and Fira Code (SIL Open Font License 1.1)."
                                          + (app.about ? "\n" + app.about : "")
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Component {
        id: appearanceExtras
        ColumnLayout {
            spacing: 6
            AppLabel {
                visible: theme.fonts.uiMissing || theme.fonts.monoMissing
                Layout.leftMargin: 12
                text: "A chosen font isn't installed here, so the bundled one is used."
                color: theme.c.warning; level: "caption"
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.leftMargin: 12
                Layout.rightMargin: 12
                implicitHeight: preview.implicitHeight + 20
                radius: theme.radius.md
                color: theme.c.surfaceAlt
                border.color: theme.c.border
                Text {
                    id: preview
                    anchors.centerIn: parent
                    text: "-> => != >= === <= 1.08425"
                    color: theme.c.text
                    font.family: theme.fonts.mono
                    font.pointSize: theme.fonts.monoSize
                    font.features: theme.fonts.ligatures ? ({}) : ({ "calt": 0, "liga": 0 })
                }
            }
        }
    }

    footer: [
        AppLabel { visible: app.restartNeeded; text: "Some changes take effect after a restart."; level: "muted" },
        Item { Layout.fillWidth: true },
        AppButton { text: "Done"; primary: true; onClicked: dlg.close() }
    ]
}
