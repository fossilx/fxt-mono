import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// VS Code-style settings (spec 60): search, User / This session scopes, a sidebar of sections and
// one scrolling list of generated settings. Plugin and strategy sections come after the app's own.
Modal {
    id: dlg
    title: "Settings"
    width: Math.min(1000, parent ? parent.width - 80 : 1000)

    property string scope: "user"
    property string query: ""
    property string currentId: ""
    readonly property var all: prefs.sections
    readonly property string q: query.trim().toLowerCase()

    // pseudo sections: not settings, but listed in the sidebar and searchable
    readonly property var extras: ({
        "data-sources": { id: "data-sources", title: "Data sources", group: "builtin",
                          words: "data sources lake parquet duckdb api synthetic login account folder bars" },
        plugins: { id: "plugins", title: "Installed plugins", group: "plugins",
                   words: "plugins installed folder enable disable strategy panel types" },
        about: { id: "about", title: "About", group: "about", words: "about version license fonts charts" }
    })

    function fieldMatches(section, f) {
        if (!q) return true
        return [section.title, f.title, f.group, f.description, f.key].join(" ").toLowerCase().indexOf(q) >= 0
    }
    function inScope(section, f) {
        if (scope === "user") return true
        return section.session != null && (f.scopes || section.scopes).indexOf("session") >= 0
    }
    function visibleFields(section) {
        return section.fields.filter(f => inScope(section, f) && fieldMatches(section, f))
    }
    function extraVisible(id) {
        if (scope !== "user") return false
        return !q || (extras[id].title + " " + extras[id].words).toLowerCase().indexOf(q) >= 0
    }
    // sidebar entries in display order
    readonly property var entries: {
        const out = []
        const shown = all.filter(s => visibleFields(s).length > 0)
        for (const s of shown.filter(s => s.group === "builtin")) out.push({ id: s.id, title: s.title, indent: false })
        if (extraVisible("data-sources")) out.push({ id: "data-sources", title: "Data sources", indent: false })
        const plug = shown.filter(s => s.group === "plugins")
        if (extraVisible("plugins") || plug.length) out.push({ id: "plugins", title: "Plugins", indent: false })
        for (const s of plug) out.push({ id: s.id, title: s.title, indent: true })
        if (extraVisible("about")) out.push({ id: "about", title: "About", indent: false })
        if (scope === "session" && (!q || "change log history".indexOf(q) >= 0))
            out.push({ id: "session-log", title: "Change log", indent: false })
        return out
    }
    readonly property int matchCount: all.reduce((n, s) => n + visibleFields(s).length, 0)

    function scrollTo(id) {
        const item = sectionItems[id]
        if (!item) return
        currentId = id
        pane.contentY = Math.max(0, Math.min(item.y, pane.contentHeight - pane.height))
    }
    property var sectionItems: ({})
    function trackScroll() {
        // at the end of the list the last sections can't reach the top: keep an explicit choice
        const cur = sectionItems[currentId]
        if (pane.atYEnd && cur && cur.y >= pane.contentY - 4) return
        let best = ""
        for (const e of entries) {
            const it = sectionItems[e.id]
            if (it && it.visible && it.y <= pane.contentY + 24) best = e.id
        }
        currentId = best || (entries.length ? entries[0].id : "")
    }

    onOpened: { if (!prefs.hasSession) scope = "user"; search.forceActiveFocus() }
    onScopeChanged: pane.contentY = 0
    onQueryChanged: pane.contentY = 0

    Item {
        Layout.fillWidth: true
        implicitHeight: Math.min(640, (dlg.parent ? dlg.parent.height : 800) - 210)

        ColumnLayout {
            anchors.fill: parent
            spacing: 10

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

            // scope tabs
            RowLayout {
                Layout.fillWidth: true
                spacing: 0
                Repeater {
                    model: [{ id: "user", label: "User" }, { id: "session", label: "This session" }]
                    delegate: AbstractButton {
                        id: tab
                        required property var modelData
                        readonly property bool current: dlg.scope === modelData.id
                        enabled: modelData.id === "user" || prefs.hasSession
                        implicitWidth: tabText.implicitWidth + 24
                        implicitHeight: 30
                        hoverEnabled: true
                        onClicked: dlg.scope = modelData.id
                        contentItem: AppLabel {
                            id: tabText
                            text: tab.modelData.label
                            horizontalAlignment: Text.AlignHCenter
                            color: tab.current ? theme.c.text : tab.enabled ? theme.c.textMuted : theme.c.textFaint
                        }
                        background: Rectangle {
                            color: "transparent"
                            Rectangle {
                                anchors.bottom: parent.bottom
                                width: parent.width; height: 2
                                color: tab.current ? theme.c.accent : tab.hovered && tab.enabled ? theme.c.border : "transparent"
                            }
                        }
                        ToolTip.visible: hovered && !enabled
                        ToolTip.text: "Open a session to change settings for it only"
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.alignment: Qt.AlignBottom; height: 1; color: theme.c.border }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 14

                // sidebar
                ListView {
                    id: side
                    Layout.preferredWidth: 190
                    Layout.fillHeight: true
                    clip: true
                    model: dlg.entries
                    boundsBehavior: Flickable.StopAtBounds
                    delegate: AbstractButton {
                        id: entry
                        required property var modelData
                        readonly property bool current: dlg.currentId === modelData.id
                        width: ListView.view.width
                        implicitHeight: 28
                        hoverEnabled: true
                        onClicked: dlg.scrollTo(modelData.id)
                        contentItem: AppLabel {
                            leftPadding: entry.modelData.indent ? 22 : 10
                            text: entry.modelData.title
                            elide: Text.ElideRight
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

                // settings list
                Flickable {
                    id: pane
                    objectName: "settingsPane"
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
                            visible: dlg.scope === "session"
                            Layout.fillWidth: true
                            Layout.bottomMargin: 6
                            wrapMode: Text.Wrap
                            level: "faint"
                            text: "Values set here are saved in the open session's file and override your user "
                                  + "settings for that session only. Only strategy and plugin settings can be set per session."
                        }
                        AppLabel {
                            visible: dlg.entries.length === 0
                            Layout.topMargin: 30
                            Layout.alignment: Qt.AlignHCenter
                            level: "muted"
                            text: dlg.q ? "No settings match “" + dlg.query + "”"
                                        : "Nothing to set per session for this strategy."
                        }

                        Repeater {
                            model: dlg.entries
                            delegate: ColumnLayout {
                                id: sec
                                required property var modelData
                                readonly property var section: dlg.all.find(s => s.id === modelData.id) || null
                                readonly property var fields: section ? dlg.visibleFields(section) : []
                                Layout.fillWidth: true
                                spacing: 2
                                Component.onCompleted: { dlg.sectionItems[modelData.id] = sec }
                                Component.onDestruction: { if (dlg.sectionItems[modelData.id] === sec) delete dlg.sectionItems[modelData.id] }

                                AppLabel {
                                    Layout.topMargin: 14
                                    text: sec.modelData.id === "plugins" ? "Plugins" : sec.modelData.title
                                    level: "heading"
                                }
                                AppLabel {
                                    visible: !!sec.section && sec.section.group === "plugins" && sec.section.description !== ""
                                    Layout.fillWidth: true
                                    wrapMode: Text.Wrap
                                    level: "faint"
                                    text: sec.section ? sec.section.description : ""
                                }
                                Repeater {
                                    model: sec.section && sec.section.problems ? sec.section.problems : []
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
                                    model: sec.fields
                                    delegate: SettingField {
                                        required property var modelData
                                        section: sec.section
                                        field: modelData
                                        scope: dlg.scope
                                        onRestartNeeded: restartPrompt.open()
                                    }
                                }

                                // extras after the generated rows
                                Loader {
                                    Layout.fillWidth: true
                                    active: sec.modelData.id === "appearance" && dlg.scope === "user"
                                    visible: active
                                    sourceComponent: fontExtras
                                }
                                Loader {
                                    Layout.fillWidth: true
                                    active: sec.modelData.id === "data-sources" && dlg.scope === "user"
                                    visible: active
                                    sourceComponent: dataSourceExtras
                                }
                                Loader {
                                    Layout.fillWidth: true
                                    active: sec.modelData.id === "plugins" && dlg.scope === "user"
                                    visible: active
                                    sourceComponent: pluginExtras
                                }
                                Loader {
                                    Layout.fillWidth: true
                                    active: sec.modelData.id === "session-log" && dlg.scope === "session"
                                    visible: active
                                    sourceComponent: sessionLogExtras
                                }
                                Loader {
                                    Layout.fillWidth: true
                                    active: sec.modelData.id === "about"
                                    visible: active
                                    sourceComponent: aboutExtras
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Component {
        id: fontExtras
        ColumnLayout {
            spacing: 6
            AppLabel {
                visible: theme.fonts.uiMissing
                Layout.leftMargin: 12
                text: "The chosen UI font isn't installed here; using the bundled Inter."
                color: theme.c.warning; level: "caption"
            }
            AppLabel {
                visible: theme.fonts.monoMissing
                Layout.leftMargin: 12
                text: "The chosen monospace font isn't installed here; using the bundled Fira Code."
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
                    text: "-> => != >= === <= 1.08425  `code`"
                    color: theme.c.text
                    font.family: theme.fonts.mono
                    font.pointSize: theme.fonts.monoSize
                    font.features: theme.fonts.ligatures ? ({}) : ({ "calt": 0, "liga": 0 })
                }
            }
        }
    }

    // the open session's change log (spec 21): session settings, name, address name, data source
    Component {
        id: sessionLogExtras
        ColumnLayout {
            id: logCol
            spacing: 4
            readonly property var entries: {
                dlg.all                                   // re-read whenever a setting changes
                const r = JSON.parse(session.sessionLog())
                return r.ok ? r.data : []
            }
            function describe(e) {
                if (e.kind === "setting") {
                    const i = e.key.lastIndexOf("/")
                    const sec = dlg.all.find(s => s.id === e.key.slice(0, i))
                    const f = sec ? sec.fields.find(f => f.key === e.key.slice(i + 1)) : null
                    return (f ? (f.group ? f.group + ": " : "") + f.title : e.key)
                }
                return { name: "Session name", slug: "Address name", source: "Data source" }[e.kind] || e.kind
            }
            function val(v, kind) {
                if (v === null || v === undefined) return kind === "setting" ? "your user setting" : "—"
                return typeof v === "object" ? JSON.stringify(v) : String(v)
            }
            AppLabel {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                level: "faint"
                text: "Changes to this session's settings, name, address name and data source, newest first. "
                      + "Kept in the session file."
            }
            AppLabel { visible: logCol.entries.length === 0; text: "No changes yet."; level: "muted"; Layout.topMargin: 4 }
            Repeater {
                model: logCol.entries
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 12
                    AppLabel {
                        text: new Date(modelData.at).toLocaleString(Qt.locale(), "yyyy-MM-dd HH:mm")
                        level: "caption"; color: theme.c.textFaint; font.family: theme.fonts.mono
                    }
                    AppLabel {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        level: "caption"
                        text: logCol.describe(modelData) + ":  " + logCol.val(modelData.old, modelData.kind)
                              + "  →  " + logCol.val(modelData.new, modelData.kind)
                    }
                }
            }
        }
    }

    Component {
        id: dataSourceExtras
        DataSourceList {}
    }

    Component {
        id: pluginExtras
        ColumnLayout {
            spacing: 8
            AppLabel {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                level: "faint"
                text: "Strategies and panel types come from plugins. Put your own in the plugins folder "
                      + "(a Python package or a single .py file). Enabling, disabling or adding plugins takes effect after a restart."
            }
            RowLayout {
                Layout.fillWidth: true
                AppLabel { text: plugins.folder; level: "muted"; font.family: theme.fonts.mono; elide: Text.ElideMiddle; Layout.fillWidth: true }
                AppButton { text: "Open plugins folder"; subtle: true; onClicked: plugins.openFolder() }
            }
            PluginList {
                Layout.fillWidth: true
                settingsSections: dlg.all.filter(s => s.group === "plugins")
                onOpenSection: id => { dlg.query = ""; dlg.scope = "user"; Qt.callLater(dlg.scrollTo, id) }
            }
        }
    }

    Component {
        id: aboutExtras
        AppLabel {
            wrapMode: Text.Wrap
            level: "muted"
            text: "fxt-journal " + app.version + "\nFonts: Inter and Fira Code (SIL Open Font License 1.1).\nCharts: TradingView Lightweight Charts™ (Apache 2.0)."
        }
    }

    footer: [
        AppLabel {
            visible: app.restartNeeded || plugins.restartNeeded
            text: "Some changes take effect after a restart."
            level: "faint"
        },
        Item { Layout.fillWidth: true },
        AppButton { text: "Done"; primary: true; onClicked: dlg.close() }
    ]
}
