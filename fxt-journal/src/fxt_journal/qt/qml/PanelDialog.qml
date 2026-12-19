import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"
import "panels"

// Panel dialog (spec 06): a summary grid cell opened full size. The panel works normally here and
// edits the same state as on its analysis page; the row's analysis notes sit beside it.
Popup {
    id: dlg
    property var view                      // PeriodView
    property string rowId: ""
    property var row: null                 // fresh RowView, read when opened
    signal closedWithChanges(var rowIds)   // the rows shown while it was open (they may have changed)
    property var visited: []

    readonly property var cells: view ? view.summary.cells.map(c => c.row) : []
    // share of the body height given to the panel; saved per session (ui_state)
    property real split: view && view.ui.panel_dialog_split ? view.ui.panel_dialog_split : 0.68
    readonly property int index: cells.indexOf(rowId)

    function openRow(id) {
        rowId = id
        visited = [id]
        reload()
        open()
    }
    function reload() {
        const r = JSON.parse(session.rowView(view.id, rowId))
        if (!r.ok) { win.toast(r.error); return }
        row = r.data
    }
    function step(delta) {
        const i = index + delta
        if (i < 0 || i >= cells.length) return
        rowId = cells[i]
        if (visited.indexOf(rowId) < 0) visited = visited.concat([rowId])
        row = null                         // drop the old panel first, so the next one is built fresh
        reload()
    }

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: parent ? parent.width - 80 : 1200
    height: parent ? parent.height - 80 : 800
    modal: false                           // the window draws its own backdrop (see Modal.qml)
    dim: false
    focus: true
    padding: 0
    closePolicy: Popup.CloseOnEscape
    onOpened: win.pushModal(dlg)
    onClosed: { win.popModal(dlg); row = null; dlg.closedWithChanges(visited) }

    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 100 } }

    background: Rectangle {
        radius: theme.radius.lg
        color: theme.c.surface
        border.color: theme.c.borderStrong
    }

    Shortcut { sequence: "Ctrl+PgDown"; enabled: dlg.opened; onActivated: dlg.step(1) }
    Shortcut { sequence: "Ctrl+PgUp"; enabled: dlg.opened; onActivated: dlg.step(-1) }

    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 14
            Layout.bottomMargin: 8
            spacing: 8
            IconButton {
                iconName: "chevron-left"
                tip: "Previous panel (Ctrl+PgUp)"
                enabled: dlg.index > 0
                opacity: enabled ? 1 : 0.35
                onClicked: dlg.step(-1)
            }
            IconButton {
                iconName: "chevron-right"
                tip: "Next panel (Ctrl+PgDn)"
                enabled: dlg.index >= 0 && dlg.index < dlg.cells.length - 1
                opacity: enabled ? 1 : 0.35
                onClicked: dlg.step(1)
            }
            AppLabel { text: dlg.row ? dlg.row.title : ""; level: "heading" }
            AppLabel { text: dlg.rowId; level: "faint"; font.family: theme.fonts.mono }
            AppLabel {
                text: (dlg.index + 1) + " / " + dlg.cells.length
                level: "faint"
                Layout.leftMargin: 6
            }
            Item { Layout.fillWidth: true }
            IconButton { iconName: "close"; iconSize: 14; tip: "Close (Esc)"; onClicked: dlg.close() }
        }

        // Rebuilt per row, so each panel starts from its own saved state.
        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 14
            Layout.topMargin: 0
            active: dlg.row !== null && dlg.opened
            // panel above, notes below; the divider between them resizes the panel
            sourceComponent: Item {
                id: body
                readonly property real minPanel: 160
                readonly property real minNotes: 90
                readonly property real panelHeight: Math.max(minPanel, Math.min(height - minNotes - divider.height,
                                                                                  height * dlg.split))
                PanelHost {
                    id: panelHost
                    anchors { left: parent.left; right: parent.right; top: parent.top }
                    height: body.panelHeight
                    periodId: dlg.view.id
                    rowId: dlg.rowId
                    side: "analysis"
                    view: dlg.row.analysis
                }
                Item {
                    id: divider
                    anchors { left: parent.left; right: parent.right; top: panelHost.bottom }
                    height: 12
                    Rectangle {
                        anchors.centerIn: parent
                        width: 44; height: 4; radius: 2
                        color: dragArea.containsMouse || dragArea.pressed ? theme.c.accent : theme.c.borderStrong
                    }
                    MouseArea {
                        id: dragArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.SplitVCursor
                        preventStealing: true
                        property real startY: 0
                        property real startSplit: 0
                        onPressed: mouse => { startY = mapToItem(body, 0, mouse.y).y; startSplit = body.panelHeight / body.height }
                        onPositionChanged: mouse => {
                            if (!pressed) return
                            const y = mapToItem(body, 0, mouse.y).y
                            dlg.split = Math.min(0.9, Math.max(0.2, startSplit + (y - startY) / body.height))
                        }
                        onReleased: session.setUi("panel_dialog_split", JSON.stringify(dlg.split))
                        onDoubleClicked: { dlg.split = 0.68; session.setUi("panel_dialog_split", JSON.stringify(dlg.split)) }
                    }
                    ToolTip.visible: dragArea.containsMouse && !dragArea.pressed
                    ToolTip.delay: 700
                    ToolTip.text: "Drag to resize · double-click to reset"
                }
                NotesBox {
                    anchors { left: parent.left; right: parent.right; top: divider.bottom; bottom: parent.bottom }
                    title: "Analysis notes"
                    periodId: dlg.view.id
                    focusPair: dlg.rowId + "/analysis"
                    text: dlg.row.analysis_notes
                    placeholder: dlg.row.analysis_prompt || "Notes (optional)"
                    markEdits: dlg.view.phase === "reveal"
                    editedAfterReveal: dlg.row.analysis_edited_after_reveal || ""
                    onEdited: text => session.saveNote(dlg.view.id, dlg.rowId, "analysis", text)
                }
            }
        }
    }
}
