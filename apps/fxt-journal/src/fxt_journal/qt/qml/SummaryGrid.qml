import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"
import "panels"

// Summary grid (spec 06): every analysis panel at once, view-only. Click a cell to open the panel.
// Cells are placed like a grid layout (in order, first slot where their span fits), but column widths
// and grid-row heights can be dragged; the sizes are saved per session (ui "summary_layout").
Item {
    id: grid
    property var view
    property var highlights: []            // address highlights (spec 07), all rows
    signal openCell(string rowId)

    readonly property var summary: view ? view.summary : null
    readonly property int maxColumns: summary ? summary.columns : 2
    readonly property int columns: summary
        ? Math.max(1, Math.min(maxColumns, Math.floor((width + spacing) / (summary.min_cell_width + spacing)))) : 1
    readonly property real spacing: 10
    readonly property var cells: summary ? summary.cells : []

    // ---- saved sizes ({} = even): col_weights apply only at the column count they were made for
    property var custom: view && view.ui && view.ui.summary_layout ? view.ui.summary_layout : ({})
    onViewChanged: custom = view && view.ui && view.ui.summary_layout ? view.ui.summary_layout : ({})
    readonly property bool customized: Object.keys(custom).length > 0
    readonly property var weights: {
        const w = custom.col_weights
        return w && custom.columns === columns && w.length === columns ? w : Array(columns).fill(1)
    }
    readonly property var rowHeights: {
        const out = []
        for (let r = 0; r < placement.rows; r++)
            out.push(custom.row_heights && custom.row_heights[r] ? custom.row_heights[r] : (summary ? summary.cell_height : 280))
        return out
    }
    function save(patch) {
        custom = Object.assign({}, custom, patch)
        session.setUi("summary_layout", JSON.stringify(custom))
    }
    function resetLayout() {
        custom = ({})
        session.setUi("summary_layout", JSON.stringify({}))
    }

    // ---- placement: [{col, row, colSpan, rowSpan}] per cell, and the number of grid rows
    readonly property var placement: {
        const taken = []
        const out = []
        let rows = 0
        const free = (r, c, cs, rs) => {
            for (let i = r; i < r + rs; i++)
                for (let j = c; j < c + cs; j++)
                    if (taken[i] && taken[i][j]) return false
            return true
        }
        for (const cell of cells) {
            const cs = Math.min(cell.col_span, columns), rs = Math.max(1, cell.row_span)
            let r = 0, c = 0
            for (;; r++) {
                let found = -1
                for (c = 0; c + cs <= columns; c++) if (free(r, c, cs, rs)) { found = c; break }
                if (found >= 0) { c = found; break }
            }
            for (let i = r; i < r + rs; i++) {
                taken[i] = taken[i] || []
                for (let j = c; j < c + cs; j++) taken[i][j] = true
            }
            out.push({ col: c, row: r, colSpan: cs, rowSpan: rs })
            rows = Math.max(rows, r + rs)
        }
        return { cells: out, rows: rows }
    }

    // ---- geometry
    readonly property var colX: {
        const total = weights.reduce((a, b) => a + b, 0)
        const avail = Math.max(0, width - spacing * (columns - 1))
        const xs = [0]
        for (let i = 0; i < columns; i++) xs.push(xs[i] + avail * weights[i] / total + spacing)
        return xs                                   // xs[i] = left of column i; xs[columns] - spacing = right edge
    }
    readonly property var rowY: {
        const ys = [0]
        for (let i = 0; i < rowHeights.length; i++) ys.push(ys[i] + rowHeights[i] + spacing)
        return ys
    }
    implicitHeight: (rowY.length > 1 ? rowY[rowY.length - 1] - spacing : 0) + 4
    function cellRect(p) {
        const x0 = colX[p.col], x1 = colX[p.col + p.colSpan], y0 = rowY[p.row], y1 = rowY[p.row + p.rowSpan]
        if ([x0, x1, y0, y1].some(v => v === undefined)) return { x: 0, y: 0, w: 0, h: 0 }   // mid-update
        return { x: x0, y: y0, w: x1 - x0 - spacing, h: y1 - y0 - spacing }
    }
    // a column boundary b (between b-1 and b) is open in grid row r unless a cell spans across it there
    function boundaryOpen(b, r) {
        return !placement.cells.some(p => p.row <= r && r < p.row + p.rowSpan && p.col < b && b < p.col + p.colSpan)
    }
    function rowBoundaryOpen(r, c) {                // between grid rows r and r+1, in column c
        return !placement.cells.some(p => p.col <= c && c < p.col + p.colSpan && p.row <= r && r + 1 < p.row + p.rowSpan)
    }

    // rebuild the cells showing these rows (after the panel dialog changed them)
    function refreshRows(rowIds) {
        for (let i = 0; i < cellRepeater.count; i++) {
            const it = cellRepeater.itemAt(i)
            if (it && rowIds.indexOf(it.modelData.row) >= 0) it.reload()
        }
    }

    Repeater {
        id: cellRepeater
        model: grid.cells
        delegate: Rectangle {
            id: cell
            required property var modelData
            required property int index
            readonly property var place: grid.placement.cells[index] || { col: 0, row: 0, colSpan: 1, rowSpan: 1 }
            readonly property var rect: grid.cellRect(place)
            readonly property var row: grid.view.rows.find(r => r.id === modelData.row)
            readonly property bool showNotes: grid.summary.show_row_notes
            readonly property var cellHighlights: grid.highlights.filter(h => h.row === modelData.row)
            function reload() { host.rebuild() }
            x: rect.x; y: rect.y; width: rect.w; height: rect.h
            color: theme.c.surface
            radius: theme.radius.lg
            border.color: hover.hovered || cell.activeFocus || cellHighlights.length ? theme.c.accent : theme.c.border
            border.width: cellHighlights.length ? 2 : 1
            activeFocusOnTab: true
            Keys.onReturnPressed: grid.openCell(modelData.row)
            Keys.onEnterPressed: grid.openCell(modelData.row)

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 6
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    AppLabel { text: cell.row ? cell.row.title : cell.modelData.row; font.weight: Font.DemiBold; elide: Text.ElideRight }
                    AppLabel { text: cell.modelData.row; level: "faint"; font.family: theme.fonts.mono; font.pointSize: theme.fonts.monoSize * 0.85 }
                    // the row's call (spec 21), read-only here
                    AppLabel {
                        readonly property var opt: cell.row && cell.row.call && grid.view && grid.view.inputs
                            ? cell.row.call.options.find(o => o.value === grid.view.inputs[cell.row.call.key]) || null : null
                        visible: opt !== null
                        text: opt ? opt.label : ""
                        level: "caption"
                        font.weight: Font.DemiBold
                        color: !opt ? theme.c.textMuted : opt.tone === "positive" ? theme.c.positive
                             : opt.tone === "negative" ? theme.c.negative : theme.c.textMuted
                    }
                    Item { Layout.fillWidth: true }
                    Icon { name: "expand"; size: 14; color: hover.hovered ? theme.c.accent : theme.c.textFaint }
                }
                PanelHost {
                    id: host
                    visible: !!(cell.row && cell.row.analysis)
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    periodId: grid.view.id
                    rowId: cell.modelData.row
                    side: "analysis"
                    view: cell.row ? cell.row.analysis : null
                    viewOnly: true
                    referenceHeight: cell.row ? (cell.row.layout.height || cell.row.default_height) : 0
                    highlights: cell.cellHighlights.filter(h => (!h.side || h.side === "analysis") && (h.marker || h.x))
                        .map(h => ({ marker: h.marker || null, x: h.x ? Date.parse(h.x) / 1000 : null,
                                     x2: h.x2 ? Date.parse(h.x2) / 1000 : null, y: h.y ? parseFloat(h.y) : null }))
                }
                AppLabel {                                 // start of the row's analysis notes
                    visible: cell.showNotes
                    Layout.fillWidth: true
                    Layout.preferredHeight: visible ? implicitHeight : 0
                    maximumLineCount: 2
                    wrapMode: Text.Wrap
                    elide: Text.ElideRight
                    level: cell.row && cell.row.analysis_notes ? "muted" : "faint"
                    text: cell.row && cell.row.analysis_notes
                          ? cell.row.analysis_notes.replace(/[#*_`>\[\]]/g, "").replace(/\s+/g, " ").trim()
                          : "No notes"
                }
            }
            // The whole cell is one button: the chart underneath is view-only.
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: grid.openCell(cell.modelData.row)
            }
            HoverHandler { id: hover }
            ToolTip.visible: hover.hovered
            ToolTip.delay: 900
            ToolTip.text: "Open " + (cell.row ? cell.row.title : "") + " (click or Enter)"
        }
    }

    // ---- column dividers: one segment per grid row where no cell spans the boundary
    Repeater {
        model: grid.columns > 1 ? (grid.columns - 1) * grid.placement.rows : 0
        delegate: Item {
            id: vdiv
            objectName: "colDivider"
            required property int index
            readonly property int boundary: 1 + Math.floor(index / grid.placement.rows)     // between boundary-1 and boundary
            readonly property int gridRow: index % grid.placement.rows
            visible: grid.boundaryOpen(boundary, gridRow)
            z: 2
            x: (grid.colX[boundary] || 0) - grid.spacing - 2
            y: grid.rowY[gridRow] || 0
            width: grid.spacing + 4
            height: grid.rowHeights[gridRow] || 0
            property real startX: 0
            property var startWeights: []
            Rectangle {
                anchors.centerIn: parent
                width: 3; height: Math.min(48, parent.height * 0.4); radius: 1.5
                color: vdrag.pressed ? theme.c.accent : vhover.hovered ? theme.c.borderStrong : "transparent"
            }
            HoverHandler { id: vhover; cursorShape: Qt.SplitHCursor }
            MouseArea {
                id: vdrag
                anchors.fill: parent
                cursorShape: Qt.SplitHCursor
                preventStealing: true
                onPressed: ev => { vdiv.startX = mapToItem(grid, ev.x, 0).x; vdiv.startWeights = grid.weights.slice() }
                onPositionChanged: ev => {
                    if (!pressed) return
                    const dx = mapToItem(grid, ev.x, 0).x - vdiv.startX
                    const w = vdiv.startWeights.slice()
                    const total = w.reduce((a, b) => a + b, 0)
                    const avail = Math.max(1, grid.width - grid.spacing * (grid.columns - 1))
                    const minW = total * Math.max(160, grid.summary.min_cell_width * 0.5) / avail
                    const a = vdiv.boundary - 1, b = vdiv.boundary
                    const pair = w[a] + w[b]
                    const delta = dx / avail * total
                    w[a] = Math.max(minW, Math.min(pair - minW, vdiv.startWeights[a] + delta))
                    w[b] = pair - w[a]
                    grid.custom = Object.assign({}, grid.custom, { columns: grid.columns, col_weights: w })
                }
                onReleased: grid.save({ columns: grid.columns, col_weights: grid.weights })
                onDoubleClicked: grid.save({ columns: grid.columns, col_weights: Array(grid.columns).fill(1) })
            }
        }
    }

    // ---- row dividers: below each grid row, one segment per column where no cell spans across
    Repeater {
        model: grid.placement.rows * grid.columns
        delegate: Item {
            id: hdiv
            objectName: "rowDivider"
            required property int index
            readonly property int gridRow: Math.floor(index / grid.columns)
            readonly property int col: index % grid.columns
            visible: grid.rowBoundaryOpen(gridRow, col)
            z: 2
            x: grid.colX[col] || 0
            y: (grid.rowY[gridRow + 1] || 0) - grid.spacing - 2
            width: Math.max(0, (grid.colX[col + 1] || 0) - (grid.colX[col] || 0) - grid.spacing)
            height: grid.spacing + 4
            property real startY: 0
            property real startH: 0
            Rectangle {
                anchors.centerIn: parent
                height: 3; width: Math.min(56, parent.width * 0.3); radius: 1.5
                color: hdrag.pressed ? theme.c.accent : hhover.hovered ? theme.c.borderStrong : "transparent"
            }
            HoverHandler { id: hhover; cursorShape: Qt.SplitVCursor }
            MouseArea {
                id: hdrag
                anchors.fill: parent
                cursorShape: Qt.SplitVCursor
                preventStealing: true
                onPressed: ev => { hdiv.startY = mapToItem(grid, 0, ev.y).y; hdiv.startH = grid.rowHeights[hdiv.gridRow] }
                onPositionChanged: ev => {
                    if (!pressed) return
                    const h = grid.rowHeights.slice()
                    h[hdiv.gridRow] = Math.round(Math.max(140, Math.min(2000, hdiv.startH + mapToItem(grid, 0, ev.y).y - hdiv.startY)))
                    grid.custom = Object.assign({}, grid.custom, { row_heights: h })
                }
                onReleased: grid.save({ row_heights: grid.rowHeights })
                onDoubleClicked: {
                    const h = grid.rowHeights.slice()
                    h[hdiv.gridRow] = grid.summary.cell_height
                    grid.save({ row_heights: h })
                }
            }
        }
    }
}
