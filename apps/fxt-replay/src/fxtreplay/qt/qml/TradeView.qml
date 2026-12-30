import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// One trade: its figures, tags, and everything that happened to it, with the notes.
ColumnLayout {
    id: root
    required property var review
    required property var player
    readonly property var t: review.trade
    spacing: 0

    // A note, or a way to write one. Editing starts with a click.
    component Note: ColumnLayout {
        id: note
        property int seq
        property string value
        property bool editing: false
        function edit() {
            root.player.pause()                              // a new event would take the text away
            editing = true
            field.text = value
            field.forceActiveFocus()
        }
        Layout.fillWidth: true
        AppLabel {
            objectName: "note" + note.seq
            visible: !note.editing
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: note.value || "Add a note"
            color: note.value ? theme.c.text : hover.hovered ? theme.c.accent : theme.c.textFaint
            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: note.edit() }
        }
        AppTextField {
            id: field
            objectName: "noteField" + note.seq
            visible: note.editing
            Layout.fillWidth: true
            placeholderText: "Note"
            Keys.onEscapePressed: note.editing = false
            onEditingFinished: {
                if (!note.editing) return
                note.editing = false
                if (text.trim() !== note.value) root.review.setNote(note.seq, text)
            }
        }
    }

    BackBar { title: (root.t.symbol || "") + (root.t.side === "buy" ? "  Buy  " : "  Sell  ") + (root.t.size || ""); onBack: root.review.back() }
    Flickable {
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentHeight: body.implicitHeight + 14
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}

        ColumnLayout {
            id: body
            x: 14
            width: parent.width - 28
            spacing: 8

            AppLabel {
                objectName: "tradeResult"
                text: root.t.profit || ""
                level: "heading"
                font.family: theme.fonts.mono
                color: root.t.sign > 0 ? theme.c.positive : root.t.sign < 0 ? theme.c.negative : theme.c.text
            }
            AppLabel {
                visible: root.t.ambiguous === true
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                level: "caption"
                color: theme.c.warning
                text: "Ambiguous: the prices don't tell in which order things happened, so the worse was assumed."
            }
            Repeater {
                model: (root.t.rows || []).length            // the rows stay while an open trade's figures change
                RowLayout {
                    id: figure
                    required property int index
                    readonly property var f: (root.t.rows || [])[index] || { label: "", value: "" }
                    Layout.fillWidth: true
                    AppLabel { text: figure.f.label; level: "muted"; Layout.fillWidth: true }
                    AppLabel { text: figure.f.value; font.family: theme.fonts.mono }
                }
            }
            AppButton { objectName: "showTrade"; Layout.fillWidth: true; focusPolicy: Qt.NoFocus; text: "Show on the charts"; onClicked: root.review.show() }

            AppLabel { text: "Tags"; font.weight: Font.DemiBold; Layout.topMargin: 6 }
            PriceField {
                objectName: "tagsField"
                Layout.fillWidth: true
                mono: false
                placeholderText: "breakout, london"
                value: root.review.tags
                onCommitted: text => root.review.setTags(text)
            }

            AppLabel { text: "History"; font.weight: Font.DemiBold; Layout.topMargin: 6 }
            Repeater {
                model: root.review.history
                ColumnLayout {
                    id: entry
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.bottomMargin: 4
                    spacing: 2
                    AppLabel { text: entry.modelData.at; level: "caption" }
                    AppLabel { text: entry.modelData.text; Layout.fillWidth: true; wrapMode: Text.Wrap; level: "muted" }
                    Note { seq: entry.modelData.seq; value: entry.modelData.note }
                }
            }
            AppTextField {
                objectName: "newNote"
                Layout.fillWidth: true
                placeholderText: "Write what you think of it now"
                onAccepted: { const said = text; text = ""; root.review.addNote(said) }
            }
        }
    }
}
