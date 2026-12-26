import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// Choose the open session's data source (spec 31). Shows, for the selected source, what this
// session's charts would miss in it.
Modal {
    id: dlg
    title: "Data source for this session"
    width: Math.min(600, parent ? parent.width - 80 : 600)

    property string current: ""
    property string selected: ""
    property var coverage: []
    property bool checking: false
    signal chosen()

    function openFor(slug) {
        current = slug
        const avail = sources.list.filter(s => s.available)
        const start = avail.find(s => s.slug === slug) || avail.find(s => s.is_default) || avail[0]
        select(start ? start.slug : "")
        open()
    }
    function select(slug) {
        selected = slug
        if (!slug) { coverage = []; return }
        coverage = []
        checking = true
        Qt.callLater(() => {
            const r = JSON.parse(sources.sessionCoverage(slug))
            coverage = r.ok ? r.data : [r.error]
            checking = false
        })
    }
    function apply() {
        const r = JSON.parse(session.setSource(selected))
        if (!r.ok) { win.toast(r.error); return }
        chosen()
        close()
        win.toast("Charts now use “" + (sources.list.find(s => s.slug === selected) || {}).name + "”")
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 6
        AppLabel {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "muted"
            text: "The session's notes and drawings stay as they are; charts are redrawn from the chosen source."
        }
        Repeater {
            model: sources.list.filter(s => s.available)
            delegate: AbstractButton {
                id: opt
                required property var modelData
                readonly property bool isSel: dlg.selected === modelData.slug
                Layout.fillWidth: true
                implicitHeight: oc.implicitHeight + 16
                hoverEnabled: true
                onClicked: dlg.select(modelData.slug)
                background: Rectangle {
                    radius: theme.radius.md
                    color: opt.isSel ? theme.c.accentSoft : opt.hovered ? theme.c.surfaceHover : theme.c.surfaceAlt
                    border.color: opt.isSel ? theme.c.accent : theme.c.border
                }
                contentItem: ColumnLayout {
                    id: oc
                    spacing: 2
                    RowLayout {
                        Layout.leftMargin: 12; Layout.rightMargin: 12; Layout.topMargin: 8
                        AppLabel { text: opt.modelData.name; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                        AppLabel { visible: opt.modelData.slug === dlg.current; text: "current"; level: "caption"; color: theme.c.textFaint }
                    }
                    AppLabel {
                        Layout.leftMargin: 12; Layout.rightMargin: 12; Layout.bottomMargin: 8
                        Layout.fillWidth: true
                        elide: Text.ElideMiddle
                        level: "caption"
                        color: theme.c.textMuted
                        text: opt.modelData.type_name + "  ·  " + opt.modelData.slug + (opt.modelData.summary ? "  ·  " + opt.modelData.summary : "")
                    }
                }
            }
        }
        AppLabel {
            Layout.fillWidth: true
            Layout.topMargin: 6
            wrapMode: Text.Wrap
            level: "caption"
            color: dlg.coverage.length ? theme.c.warning : theme.c.positive
            text: dlg.checking ? "Checking…" : dlg.coverage.length
                  ? "Missing in this source:\n• " + dlg.coverage.join("\n• ")
                  : (dlg.selected ? "Has everything this session's charts use." : "")
        }
    }

    footer: [
        AppButton { text: "Manage data sources…"; subtle: true; onClicked: { dlg.close(); win.openSettings("data-sources") } },
        Item { Layout.fillWidth: true },
        AppButton { text: "Cancel"; subtle: true; onClicked: dlg.close() },
        AppButton { text: "Use this source"; primary: true; enabled: dlg.selected !== ""; onClicked: dlg.apply() }
    ]
}
