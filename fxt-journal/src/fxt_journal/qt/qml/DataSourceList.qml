import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// Settings → Data sources (spec 31): the instances, with Add / Edit / Test / Duplicate / Delete.
ColumnLayout {
    id: list
    spacing: 8

    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "faint"
        text: "Where sessions get their bars. Each session uses the source chosen when it was created. "
              + "Source types come from plugins; you can add several sources of the same type."
    }

    Repeater {
        model: sources.list
        delegate: Rectangle {
            id: card
            required property var modelData
            readonly property var item: modelData
            readonly property bool own: item.origin === "user"
            Layout.fillWidth: true
            implicitHeight: col.implicitHeight + 20
            radius: theme.radius.md
            color: theme.c.surfaceAlt
            border.color: item.is_default ? theme.c.accent : theme.c.border

            ColumnLayout {
                id: col
                x: 12; y: 10
                width: parent.width - 24
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Rectangle {
                        width: 8; height: 8; radius: 4
                        visible: card.item.status != null || !card.item.available
                        color: !card.item.available ? theme.c.negative
                             : card.item.status && card.item.status.ok ? theme.c.positive : theme.c.warning
                    }
                    AppLabel { text: card.item.name; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                    Rectangle {
                        visible: card.item.is_default
                        implicitWidth: dl.implicitWidth + 12; implicitHeight: 20; radius: 10
                        color: theme.c.accentSoft
                        AppLabel { id: dl; anchors.centerIn: parent; text: "Default"; level: "caption"; color: theme.c.accent }
                    }
                    AppButton { text: "Test"; subtle: true; onClicked: sources.testSaved(card.item.slug) }
                    AppButton { visible: card.own; text: "Edit"; subtle: true; onClicked: editor.openEdit(card.item) }
                    IconButton {
                        iconName: "more"
                        iconSize: 14
                        tip: "More"
                        onClicked: { more.target = card.item; more.popup() }
                    }
                }
                AppLabel {
                    Layout.fillWidth: true
                    level: "caption"
                    color: theme.c.textMuted
                    elide: Text.ElideMiddle
                    text: card.item.type_name + "  ·  " + card.item.slug + (card.item.summary ? "  ·  " + card.item.summary : "")
                          + (card.item.origin === "preset" ? "  ·  from a plugin" : "")
                }
                AppLabel {
                    visible: !card.item.available
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "caption"
                    color: theme.c.negative
                    text: "The '" + card.item.type + "' type isn't available: its plugin isn't loaded."
                }
                AppLabel {
                    visible: card.item.status != null
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "caption"
                    color: card.item.status && card.item.status.ok ? theme.c.positive : theme.c.warning
                    text: !card.item.status ? "" : card.item.status.ok
                          ? "Works" + (card.item.status.summary ? ": " + card.item.status.summary : "")
                          : card.item.status.problems.join("\n") + (card.item.status.summary ? "\n" + card.item.status.summary : "")
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        AppButton {
            id: addButton
            objectName: "addSourceButton"
            text: "Add data source…"
            onClicked: typeMenu.popup(addButton, 0, addButton.height + 4)
            enabled: sources.types.length > 0
        }
        Item { Layout.fillWidth: true }
    }
    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "caption"
        color: theme.c.textFaint
        text: sources.secretStorage
    }

    component MenuEntry: MenuItem {
        id: mi
        property bool danger: false
        implicitHeight: 32
        contentItem: AppLabel { text: mi.text; leftPadding: 6; color: !mi.enabled ? theme.c.textFaint : mi.danger ? theme.c.negative : theme.c.text; verticalAlignment: Text.AlignVCenter }
        background: Rectangle { radius: theme.radius.sm; color: mi.highlighted ? theme.c.surfaceHover : "transparent" }
    }
    Menu {
        id: typeMenu
        padding: 4
        background: Rectangle { implicitWidth: 240; radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
        Repeater {
            model: sources.types
            delegate: MenuEntry {
                required property var modelData
                text: modelData.name
                onTriggered: editor.openAdd(modelData.id)
            }
        }
    }
    Menu {
        id: more
        property var target: null
        padding: 4
        background: Rectangle { implicitWidth: 200; radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
        MenuEntry {
            text: "Use for new sessions"
            enabled: more.target && !more.target.is_default && more.target.available
            onTriggered: sources.setDefault(more.target.slug)
        }
        MenuEntry {
            text: "Duplicate"
            enabled: more.target && more.target.slug !== "synthetic" && more.target.available
            onTriggered: {
                const r = JSON.parse(sources.duplicate(more.target.slug))
                if (r.ok) editor.openEdit(sources.list.find(s => s.slug === r.data.slug))
                else win.toast(r.error)
            }
        }
        MenuEntry {
            text: "Delete…"
            danger: true
            enabled: more.target && more.target.origin === "user"
            onTriggered: { confirmDelete.target = more.target; confirmDelete.open() }
        }
    }

    DataSourceDialog { id: editor; objectName: "sourceEditor" }

    Modal {
        id: confirmDelete
        property var target: null
        title: "Delete data source"
        width: Math.min(460, parent ? parent.width - 80 : 460)
        AppLabel {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: confirmDelete.target
                  ? "Delete “" + confirmDelete.target.name + "”? Sessions that use it keep their notes and drawings, "
                    + "and ask for another source when opened. The data itself isn't touched." : ""
        }
        footer: [
            Item { Layout.fillWidth: true },
            AppButton { text: "Cancel"; subtle: true; onClicked: confirmDelete.close() },
            AppButton {
                text: "Delete"
                primary: true
                onClicked: {
                    const r = JSON.parse(sources.remove(confirmDelete.target.slug))
                    if (!r.ok) win.toast(r.error)
                    confirmDelete.close()
                }
            }
        ]
    }
}
