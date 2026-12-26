import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"
import "panels"

// One panel row (spec 05 §3/§4): analysis = [panel | notes]; reveal = [analysis column | reveal column].
// Side-by-side when wide enough, stacked otherwise. Layout is saved per row id and carries forward.
Rectangle {
    id: rowItem
    property var row
    property var view
    property var flickable

    // set by the page: reveal sections use the two-column layout; analysis pages (also after
    // reveal, then locked) use [panel | notes]
    property bool revealPhase: false
    readonly property bool orphan: row.analysis === null
    readonly property bool wide: width >= 940
    property int chartHeight: row.layout.height || row.default_height
    readonly property bool customHeight: chartHeight !== row.default_height
    readonly property int minHeight: 120
    readonly property int maxHeight: 2000
    function resetHeight() {
        chartHeight = row.default_height
        saveLayout({ height: null })
    }
    property bool collapsed: row.layout.collapsed
    // The body is destroyed while the row is collapsed, so re-expanding rebuilds the panels and
    // notes. `row` came with the period view and is stale by then (drawings, viewport and notes
    // saved since), so re-read it before the body is rebuilt.
    property bool bodyActive: !row.layout.collapsed
    onCollapsedChanged: {
        if (!collapsed) {
            const r = JSON.parse(session.rowView(view.id, row.id))
            if (r.ok) row = r.data
        }
        bodyActive = !collapsed
    }
    signal callPagesChanged()           // a call changed which rows the strategy shows (spec 21)
    property bool notesCollapsed: row.layout.notes_collapsed
    property bool analysisCollapsed: row.layout.analysis_collapsed
    readonly property int notesHeight: 170
    readonly property bool hasNotes: row.analysis_notes !== "" || row.reveal_notes !== ""

    function saveLayout(patch) { session.saveRowLayout(row.id, JSON.stringify(patch)) }
    readonly property bool isPanelRow: true
    // Address highlights for this row (spec 07): [{row, side, marker, x, x2, y, raw}]
    property var highlights: []
    readonly property bool highlighted: highlights.length > 0
    // the chart-level targets for one side (panel-only highlights just outline the row)
    function sideHighlights(side) {
        return highlights.filter(h => (!h.side || h.side === side) && (h.marker || h.x))
                         .map(h => ({ marker: h.marker || null,
                                      x: h.x ? Date.parse(h.x) / 1000 : null,
                                      x2: h.x2 ? Date.parse(h.x2) / 1000 : null,
                                      y: h.y ? parseFloat(h.y) : null }))
    }
    // Make the notes cell for `side` visible (expands the row / notes if collapsed). Used by Ctrl+E.
    function showNotes(side) {
        if (collapsed) { collapsed = false; saveLayout({ collapsed: false }) }
        if (side === "analysis" && !revealPhase && notesCollapsed) { notesCollapsed = false; saveLayout({ notes_collapsed: false }) }
        if (side === "analysis" && revealPhase && analysisCollapsed) { analysisCollapsed = false; saveLayout({ analysis_collapsed: false }) }
    }
    function saveNote(phase, text) { session.saveNote(view.id, row.id, phase, text) }

    color: theme.c.surface
    radius: theme.radius.lg
    border.color: highlighted ? theme.c.accent : theme.c.border
    border.width: highlighted ? 2 : 1
    implicitHeight: content.implicitHeight + (collapsed ? 0 : 10)
    // soft glow around a highlighted row
    Rectangle {
        visible: rowItem.highlighted
        z: -1
        anchors.fill: parent
        anchors.margins: -5
        radius: parent.radius + 5
        color: "transparent"
        border.width: 5
        border.color: Qt.alpha(theme.c.accent, 0.22)
    }

    ColumnLayout {
        id: content
        width: parent.width
        spacing: 0

        // ---- header
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            Layout.leftMargin: 6
            Layout.rightMargin: 8
            spacing: 4
            IconButton {
                iconName: rowItem.collapsed ? "chevron-right" : "chevron-down"
                tip: rowItem.collapsed ? "Expand row" : "Collapse row"
                onClicked: { rowItem.collapsed = !rowItem.collapsed; rowItem.saveLayout({ collapsed: rowItem.collapsed }) }
            }
            AppLabel { text: row.title; font.weight: Font.DemiBold }
            AppLabel { text: row.id; level: "faint"; font.family: theme.fonts.mono; font.pointSize: theme.fonts.monoSize * 0.85 }
            Rectangle {
                visible: rowItem.hasNotes
                width: 6; height: 6; radius: 3
                color: theme.c.accent
                Layout.leftMargin: 4
            }
            CallToggle {
                visible: !!row.call
                Layout.leftMargin: 10
                call: row.call || null
                periodId: rowItem.view ? rowItem.view.id : ""
                value: row.call && rowItem.view && rowItem.view.inputs ? rowItem.view.inputs[row.call.key] || "" : ""
                locked: !rowItem.view || rowItem.view.status !== "pending"
                onPagesChanged: rowItem.callPagesChanged()
            }
            Item { Layout.fillWidth: true }
            IconButton {
                visible: !rowItem.orphan
                iconName: "link"
                iconSize: 14
                tip: "Copy link to this row"
                onClicked: {
                    const r = JSON.parse(session.copyLink(rowItem.view.id, row.id))
                    win.toast(r.ok ? "Link copied: paste it into any note" : r.error)
                }
            }
            IconButton {
                visible: rowItem.customHeight && !rowItem.collapsed && !rowItem.orphan
                iconName: "reset-height"
                tip: "Reset height to default (" + row.default_height + " px)"
                onClicked: rowItem.resetHeight()
            }
            IconButton {
                visible: rowItem.revealPhase && !rowItem.collapsed
                iconName: "columns"
                active: !rowItem.analysisCollapsed
                tip: rowItem.analysisCollapsed ? "Show analysis column" : "Hide analysis column"
                onClicked: { rowItem.analysisCollapsed = !rowItem.analysisCollapsed; rowItem.saveLayout({ analysis_collapsed: rowItem.analysisCollapsed }) }
            }
            IconButton {
                visible: !rowItem.revealPhase && !rowItem.collapsed
                iconName: "pencil"
                active: !rowItem.notesCollapsed
                tip: rowItem.notesCollapsed ? "Show notes" : "Hide notes"
                onClicked: { rowItem.notesCollapsed = !rowItem.notesCollapsed; rowItem.saveLayout({ notes_collapsed: rowItem.notesCollapsed }) }
            }
        }

        // ---- body
        Loader {
            Layout.fillWidth: true
            Layout.leftMargin: 10
            Layout.rightMargin: 10
            visible: rowItem.bodyActive
            active: rowItem.bodyActive
            sourceComponent: rowItem.orphan ? orphanBody : rowItem.revealPhase ? revealBody : analysisBody
        }

        // ---- resize grip: drag to resize, double-click to reset to the default height.
        // preventStealing keeps the page (a Flickable) from turning the drag into a scroll; near the
        // top/bottom edge of the page the grip scrolls the page itself and keeps resizing.
        Item {
            visible: !rowItem.collapsed && !rowItem.orphan
            Layout.fillWidth: true
            Layout.preferredHeight: 10
            Rectangle {
                anchors.centerIn: parent
                width: 44; height: 4; radius: 2
                color: grip.containsMouse || grip.pressed ? theme.c.accent : theme.c.borderStrong
            }
            MouseArea {
                id: grip
                anchors.fill: parent
                hoverEnabled: true
                preventStealing: true
                cursorShape: Qt.SizeVerCursor
                property real startGlobalY: 0
                property real lastGlobalY: 0
                property real startContentY: 0
                property int startH: 0
                property int edgeDirection: 0           // -1 = scrolling up, 1 = down, 0 = not at an edge

                ToolTip.visible: containsMouse && !pressed
                ToolTip.delay: 900
                ToolTip.text: "Drag to resize · double-click to reset"

                function apply() {
                    const f = rowItem.flickable
                    const scrolled = f ? f.contentY - startContentY : 0
                    rowItem.chartHeight = Math.max(rowItem.minHeight, Math.min(rowItem.maxHeight,
                                                   startH + (lastGlobalY - startGlobalY) + scrolled))
                }
                onPressed: mouse => {
                    startGlobalY = lastGlobalY = mapToGlobal(mouse.x, mouse.y).y
                    startContentY = rowItem.flickable ? rowItem.flickable.contentY : 0
                    startH = rowItem.chartHeight
                }
                onPositionChanged: mouse => {
                    if (!pressed) return
                    lastGlobalY = mapToGlobal(mouse.x, mouse.y).y
                    apply()
                    const f = rowItem.flickable
                    if (f) {
                        const y = mapToItem(f, mouse.x, mouse.y).y
                        edgeDirection = y > f.height - 28 ? 1 : (y < 28 ? -1 : 0)
                    }
                }
                onReleased: { edgeDirection = 0; rowItem.saveLayout({ height: rowItem.chartHeight }) }
                onCanceled: edgeDirection = 0
                onDoubleClicked: rowItem.resetHeight()

                Timer {                                   // auto-scroll while the pointer rests at an edge
                    interval: 16
                    repeat: true
                    running: grip.pressed && grip.edgeDirection !== 0
                    onTriggered: {
                        const f = rowItem.flickable
                        if (!f) return
                        // Scroll first, then grow the row by the same amount (apply() adds the scrolled
                        // distance), so the grip stays under the pointer. When the row hits its size limit,
                        // stop scrolling down.
                        if (grip.edgeDirection > 0 && rowItem.chartHeight >= rowItem.maxHeight) return
                        f.contentY = Math.max(0, f.contentY + grip.edgeDirection * 12)
                        grip.apply()
                    }
                }
            }
        }
    }

    // ---------------------------------------------------------------- analysis phase
    Component {
        id: analysisBody
        GridLayout {
            columns: rowItem.wide ? 2 : 1
            columnSpacing: 10
            rowSpacing: 10

            PanelHost {
                Layout.fillWidth: true
                Layout.preferredWidth: 640
                Layout.preferredHeight: rowItem.chartHeight
                periodId: rowItem.view.id
                rowId: row.id
                side: "analysis"
                view: row.analysis
                flickable: rowItem.flickable
                highlights: rowItem.sideHighlights("analysis")
            }
            NotesBox {
                periodId: rowItem.view.id
                visible: !rowItem.notesCollapsed
                Layout.fillWidth: true
                Layout.preferredWidth: 320
                Layout.maximumWidth: rowItem.wide ? 460 : 100000
                Layout.preferredHeight: rowItem.wide ? rowItem.chartHeight : rowItem.notesHeight
                title: "Analysis notes"
                focusPair: row.id + "/analysis"
                text: row.analysis_notes
                placeholder: row.analysis_prompt || "Notes (optional)"
                editedAfterReveal: row.analysis_edited_after_reveal || ""
                onEdited: text => rowItem.saveNote("analysis", text)
            }
        }
    }

    // ---------------------------------------------------------------- reveal phase
    Component {
        id: revealBody
        GridLayout {
            columns: rowItem.wide && !rowItem.analysisCollapsed ? 2 : 1
            columnSpacing: 10
            rowSpacing: 10

            ColumnLayout {
                visible: !rowItem.analysisCollapsed
                Layout.fillWidth: true
                Layout.preferredWidth: 500
                Layout.alignment: Qt.AlignTop
                spacing: 8
                AppLabel { text: "Analysis"; level: "caption" }
                PanelHost {
                    Layout.fillWidth: true
                    Layout.preferredHeight: rowItem.chartHeight
                    periodId: rowItem.view.id
                    rowId: row.id
                    side: "analysis"
                    view: row.analysis
                    flickable: rowItem.flickable
                    highlights: rowItem.sideHighlights("analysis")
                }
                NotesBox {
                    periodId: rowItem.view.id
                    Layout.fillWidth: true
                    Layout.preferredHeight: rowItem.notesHeight
                    title: "Analysis notes"
                    focusPair: row.id + "/analysis"
                    text: row.analysis_notes
                    markEdits: true
                    editedAfterReveal: row.analysis_edited_after_reveal || ""
                    onEdited: text => rowItem.saveNote("analysis", text)
                }
            }

            ColumnLayout {
                id: revealCol
                Layout.fillWidth: true
                Layout.preferredWidth: 500
                Layout.alignment: Qt.AlignTop
                spacing: 8
                opacity: 0
                Component.onCompleted: opacity = 1
                Behavior on opacity { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }

                AppLabel { text: "Reveal"; level: "caption"; color: theme.chart.cutoffMarker }
                Loader {
                    Layout.fillWidth: true
                    Layout.preferredHeight: row.reveal ? rowItem.chartHeight : 44
                    sourceComponent: row.reveal ? revealChart : noRevealPanel
                }
                NotesBox {
                    periodId: rowItem.view.id
                    Layout.fillWidth: true
                    Layout.preferredHeight: rowItem.notesHeight
                    title: "Reveal notes"
                    focusPair: row.id + "/reveal"
                    text: row.reveal_notes
                    placeholder: row.reveal_prompt || "What happened? (optional)"
                    onEdited: text => rowItem.saveNote("reveal", text)
                }
            }
        }
    }
    // ---------------------------------------------------------------- a row the strategy dropped
    Component {
        id: orphanBody
        ColumnLayout {
            spacing: 8
            AppLabel {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                level: "faint"
                text: "The strategy no longer has this row." + (row.orphan_has_state
                      ? " Its saved drawings and view are kept in the session file." : "")
            }
            GridLayout {
                Layout.fillWidth: true
                columns: rowItem.wide && rowItem.view.phase === "reveal" ? 2 : 1
                columnSpacing: 10
                NotesBox {
                    Layout.fillWidth: true
                    Layout.preferredHeight: rowItem.notesHeight
                    periodId: rowItem.view.id
                    title: "Analysis notes"
                    text: row.analysis_notes
                    markEdits: rowItem.view.phase === "reveal"
                    editedAfterReveal: row.analysis_edited_after_reveal || ""
                    onEdited: text => rowItem.saveNote("analysis", text)
                }
                NotesBox {
                    visible: rowItem.view.phase === "reveal"
                    Layout.fillWidth: true
                    Layout.preferredHeight: rowItem.notesHeight
                    periodId: rowItem.view.id
                    title: "Reveal notes"
                    text: row.reveal_notes
                    onEdited: text => rowItem.saveNote("reveal", text)
                }
            }
        }
    }
    Component {
        id: revealChart
        PanelHost {
            periodId: rowItem.view.id
            rowId: row.id
            side: "reveal"
            view: row.reveal
            flickable: rowItem.flickable
            highlights: rowItem.sideHighlights("reveal")
        }
    }
    Component {
        id: noRevealPanel
        Rectangle {
            radius: theme.radius.md
            color: theme.c.surfaceAlt
            AppLabel { anchors.centerIn: parent; text: "No reveal panel for this row"; level: "faint" }
        }
    }
}
