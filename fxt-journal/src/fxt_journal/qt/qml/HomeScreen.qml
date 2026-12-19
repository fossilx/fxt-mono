import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

Rectangle {
    id: home
    color: theme.c.bg
    signal newSession()

    property var sessions: []
    property string filter: ""
    readonly property var shown: sessions.filter(s => filter === ""
        || (s.name + " " + s.slug + " " + s.strategy_name + " " + s.summary).toLowerCase().includes(filter.toLowerCase()))

    function refresh() {
        const r = JSON.parse(session.sessions())
        sessions = r.ok ? r.data : []
    }
    function openSession(item) {
        if (item.error) { win.toast(item.error); return }
        const r = JSON.parse(session.open(item.path || item.id))
        if (!r.ok) { win.toast("Couldn't open “" + item.name + "”: " + r.error); return }
        if (r.data.strategy_changed)
            win.toast("The “" + r.data.strategy_name + "” strategy has changed since this session was created. Saved periods are kept.")
    }
    function relTime(iso) {
        if (!iso) return "never opened"
        const s = (Date.now() - new Date(iso).getTime()) / 1000
        if (s < 60) return "opened just now"
        if (s < 3600) return "opened " + Math.round(s / 60) + " min ago"
        if (s < 86400) return "opened " + Math.round(s / 3600) + " h ago"
        if (s < 86400 * 30) return "opened " + Math.round(s / 86400) + " d ago"
        return "opened " + new Date(iso).toLocaleDateString()
    }

    Component.onCompleted: refresh()
    Connections { target: session; function onSessionsChanged() { home.refresh() } }
    onVisibleChanged: if (visible) refresh()

    Flickable {
        anchors.fill: parent
        contentHeight: col.implicitHeight + 80
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: col
            x: (parent.width - width) / 2
            y: Math.max(40, home.height * 0.10)
            width: Math.min(760, home.width - 64)
            spacing: 18

            AppLabel { text: "fxt-journal"; level: "title" }
            AppLabel {
                Layout.fillWidth: true
                text: "Replay history one period at a time: analyze up to the cutoff, reveal what happened, write down what you learn."
                level: "muted"
                wrapMode: Text.Wrap
            }
            RowLayout {
                spacing: 10
                AppButton { text: "+  New session"; primary: true; onClicked: home.newSession() }
                AppLabel { text: platform.primaryModifier + "+N"; level: "faint" }
            }

            Item { height: 6 }
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                AppLabel { text: "Sessions"; level: "heading"; Layout.fillWidth: true }
                AppTextField {
                    visible: home.sessions.length > 4
                    Layout.preferredWidth: 220
                    placeholderText: "Filter…"
                    onTextChanged: home.filter = text
                }
                IconButton {
                    iconName: "folder"
                    tip: "Open the sessions folder"
                    onClicked: Qt.openUrlExternally("file://" + session.folder)
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: home.shown.length ? list.implicitHeight + 2 : empty.implicitHeight + 40
                radius: theme.radius.lg
                color: theme.c.surface
                border.color: theme.c.border

                AppLabel {
                    id: empty
                    visible: home.shown.length === 0
                    anchors.centerIn: parent
                    text: home.sessions.length ? "No sessions match the filter." : "No sessions yet. Start one to begin replaying weeks."
                    level: "muted"
                }

                Column {
                    id: list
                    width: parent.width
                    y: 1
                    Repeater {
                        model: home.shown
                        delegate: AbstractButton {
                            id: entry
                            required property var modelData
                            required property int index
                            width: list.width
                            height: 64
                            hoverEnabled: true
                            onClicked: home.openSession(modelData)
                            background: Rectangle {
                                color: entry.hovered ? theme.c.surfaceHover : "transparent"
                                radius: theme.radius.lg
                                Rectangle {
                                    visible: entry.index > 0
                                    width: parent.width - 32; height: 1; x: 16
                                    color: theme.c.border
                                }
                            }
                            contentItem: RowLayout {
                                spacing: 12
                                ColumnLayout {
                                    Layout.leftMargin: 18
                                    Layout.fillWidth: true
                                    spacing: 3
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        AppLabel { text: entry.modelData.name; font.weight: Font.Medium }
                                        AppLabel {
                                            text: entry.modelData.slug
                                            level: "faint"
                                            font.family: theme.fonts.mono
                                            font.pointSize: theme.fonts.monoSize * 0.85
                                            Layout.fillWidth: true
                                            elide: Text.ElideRight
                                        }
                                    }
                                    AppLabel {
                                        Layout.fillWidth: true
                                        level: "caption"
                                        color: entry.modelData.error ? theme.c.negative : theme.c.textMuted
                                        text: entry.modelData.error ? entry.modelData.error
                                            : entry.modelData.strategy_name + "  ·  " + entry.modelData.summary + "  ·  "
                                              + entry.modelData.completed + " / " + entry.modelData.total + "  ·  "
                                              + (entry.modelData.order_mode === "shuffled" ? "shuffled" : "in order")
                                              + (entry.modelData.bookmarks ? "  ·  " + entry.modelData.bookmarks + (entry.modelData.bookmarks === 1 ? " bookmark" : " bookmarks") : "")
                                              + "  ·  " + home.relTime(entry.modelData.opened_at)
                                    }
                                }
                                // progress bar
                                Rectangle {
                                    visible: !entry.modelData.error
                                    Layout.preferredWidth: 80
                                    Layout.preferredHeight: 4
                                    radius: 2
                                    color: theme.c.surfaceAlt
                                    Rectangle {
                                        width: parent.width * (entry.modelData.total ? entry.modelData.completed / entry.modelData.total : 0)
                                        height: parent.height
                                        radius: 2
                                        color: theme.c.accent
                                    }
                                }
                                IconButton {
                                    Layout.rightMargin: 12
                                    iconName: "more"
                                    iconSize: 18
                                    tip: "More"
                                    onClicked: { menu.target = entry.modelData; menu.popup() }
                                }
                            }
                        }
                    }
                }
            }
            AppLabel {
                Layout.fillWidth: true
                text: "Each session is one file in " + session.folder + ". Changes are saved as you go."
                level: "faint"
                wrapMode: Text.WrapAnywhere
            }
        }
    }

    // ------------------------------------------------------------------ entry menu
    component MenuEntry: MenuItem {
        id: mi
        property bool danger: false
        implicitHeight: 32
        contentItem: AppLabel { text: mi.text; leftPadding: 6; color: mi.danger ? theme.c.negative : theme.c.text; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { radius: theme.radius.sm; color: mi.highlighted ? theme.c.surfaceHover : "transparent" }
    }
    Menu {
        id: menu
        property var target: null
        padding: 4
        background: Rectangle { implicitWidth: 190; radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
        MenuEntry { text: "Open"; enabled: menu.target && !menu.target.error; onTriggered: home.openSession(menu.target) }
        MenuEntry { text: "Rename…"; enabled: menu.target && !menu.target.error; onTriggered: { renameDlg.target = menu.target; renameDlg.open() } }
        MenuEntry {
            text: "Duplicate"
            enabled: menu.target && !menu.target.error
            onTriggered: {
                const r = JSON.parse(session.duplicate(menu.target.path || menu.target.id))
                win.toast(r.ok ? "Created “" + r.data.name + "”" : r.error)
            }
        }
        MenuEntry { text: "Show file"; onTriggered: Qt.openUrlExternally("file://" + session.folder) }
        MenuEntry { text: "Delete…"; danger: true; onTriggered: { deleteDlg.target = menu.target; deleteDlg.open() } }
    }

    Modal {
        id: renameDlg
        property var target: null
        title: "Rename session"
        width: Math.min(480, parent ? parent.width - 80 : 480)
        onOpened: {
            nameField.text = target ? target.name : ""
            slugEdit.text = target ? target.slug : ""
            nameField.selectAll(); nameField.forceActiveFocus()
        }
        readonly property string slugProblem: target && slugEdit.text !== target.slug
            ? (slugEdit.text ? session.slugProblem(slugEdit.text, target.path || target.id) : "The address name can't be empty") : ""
        function apply() {
            if (slugProblem) { win.toast(slugProblem); return }
            const ref = target.path || target.id
            const r = JSON.parse(session.rename(ref, nameField.text))
            if (!r.ok) { win.toast(r.error); return }
            if (slugEdit.text !== target.slug) {
                const s = JSON.parse(session.setSlug(ref, slugEdit.text))
                if (!s.ok) { win.toast(s.error); return }
            }
            close()
        }
        AppLabel { text: "Name"; level: "muted" }
        AppTextField { id: nameField; Layout.fillWidth: true; onAccepted: renameDlg.apply() }
        AppLabel { text: "Address name"; level: "muted" }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            AppLabel { text: "fxt://"; level: "faint"; font.family: theme.fonts.mono }
            AppTextField {
                id: slugEdit
                Layout.fillWidth: true
                mono: true
                validator: RegularExpressionValidator { regularExpression: /[a-z0-9-]{0,48}/ }
                onAccepted: renameDlg.apply()
            }
        }
        AppLabel {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "caption"
            color: renameDlg.slugProblem ? theme.c.negative : theme.c.textFaint
            text: renameDlg.slugProblem || "Changing it renames the file. Links inside the session keep working; "
                  + "addresses copied elsewhere (fxt://old-name/…) won't."
        }
        footer: [
            Item { Layout.fillWidth: true },
            AppButton { text: "Cancel"; subtle: true; onClicked: renameDlg.close() },
            AppButton { text: "Rename"; primary: true; onClicked: renameDlg.apply() }
        ]
    }

    Modal {
        id: deleteDlg
        property var target: null
        title: "Delete session?"
        width: Math.min(460, parent ? parent.width - 80 : 460)
        AppLabel {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "muted"
            text: deleteDlg.target
                ? "“" + deleteDlg.target.name + "” will be moved to the .trash folder inside the sessions folder. It isn't erased; you can move it back to restore it."
                : ""
        }
        footer: [
            Item { Layout.fillWidth: true },
            AppButton { text: "Cancel"; subtle: true; onClicked: deleteDlg.close() },
            AppButton {
                text: "Move to trash"
                primary: true
                onClicked: {
                    const r = JSON.parse(session.remove(deleteDlg.target.path || deleteDlg.target.id))
                    if (!r.ok) win.toast(r.error)
                    deleteDlg.close()
                }
            }
        ]
    }
}
