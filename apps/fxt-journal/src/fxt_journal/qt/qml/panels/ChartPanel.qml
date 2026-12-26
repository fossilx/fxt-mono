import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtWebChannel
import QtWebEngine
import "../components"

// Chart panel renderer: hosts assets/chart/index.html and feeds it through a WebChannel.
Rectangle {
    id: panel
    property string periodId
    property string rowId
    property string side                  // "analysis" | "reveal"
    property var view                     // PanelView from the service
    property var flickable                // page Flickable, for wheel scrolling
    // viewOnly (summary grid): a small copy of a panel whose original can still change. It shows the
    // saved state, has no tools and saves nothing; behaves like a locked panel without the badge.
    property bool viewOnly: false
    // Summary cells: the full row's height, so a fixed price scale shows the same pip range here.
    property real referenceHeight: 0
    // Address highlights (spec 07): [{marker, x, x2, y}] in seconds/prices; shown until cleared.
    property var highlights: []
    onHighlightsChanged: pushHighlights(true)
    function pushHighlights(scroll) {
        if (!bridge.isReady) return
        bridge.setHighlights(JSON.stringify({ list: highlights, scroll: scroll }))
    }
    readonly property bool locked: viewOnly || (view ? view.locked : true)
    readonly property string focusPair: rowId + "/" + side      // Ctrl+E pairs this panel with its notes
    readonly property string focusRole: "panel"
    function takeFocus() { web.forceActiveFocus() }

    color: theme.chart.background
    radius: theme.radius.md
    border.color: theme.c.border
    clip: true

    // shown over the chart when the session's data source can't deliver (spec 31)
    property string dataError: ""
    Connections {
        target: session
        function onDataChanged() { if (bridge.isReady) panel.loadBars() }     // the session's source changed
    }
    function loadBars() {
        const r = JSON.parse(session.bars(periodId, side, rowId))
        if (r.ok) { dataError = ""; bridge.setBars(JSON.stringify(r.data)) }
        else {
            dataError = r.error
            bridge.setBars(JSON.stringify({ bars: [], limit: 0, future: [], pip: 0.0001 }))
        }
    }
    // Settings as last applied (the view's copy goes stale once the panel changes them).
    property var settings: view ? view.settings : ({})
    readonly property bool magnet: !!settings.magnet
    readonly property bool showCarried: settings.show_carried !== false
    readonly property bool hasCarried: !!(view && view.carried && view.carried.length)
    // Earlier drawings (spec 11): read-only copies of previous periods' drawings of this row.
    property var imported: view ? view.imported || [] : []
    property var imports: view ? view.imports || ({}) : ({})
    onImportedChanged: if (bridge.isReady) bridge.setImported(JSON.stringify(imported))
    function refreshImports() {
        const r = JSON.parse(session.importedDrawings(periodId, rowId, side))
        if (!r.ok) { win.toast(r.error); return }
        imports = r.data.imports
        imported = r.data.imported
    }
    // n: this period's number, or null to use the row default
    function setImportOverride(n) {
        const r = JSON.parse(session.savePanelState(periodId, rowId, side, JSON.stringify({ import_periods: n })))
        if (!r.ok) { win.toast(r.error); return }
        refreshImports()
    }
    function setImportDefault(n) { setSetting("import_periods", n); refreshImports() }

    // Timeframe switching (spec 21): the strategy's choices; each timeframe keeps its own zoom.
    property string interval: view && view.state ? view.state.interval || "" : ""
    readonly property var intervalOrder: ["1M", "5M", "15M", "1H", "4H", "1D"]
    readonly property var intervalChoices: view && view.state && view.state.choices
        ? Object.keys(view.state.choices).sort((a, b) => intervalOrder.indexOf(a) - intervalOrder.indexOf(b)) : []
    readonly property bool multiSeries: !!(view && view.state && view.state.series && view.state.series.length > 1)
    property var viewports: view && view.state ? view.state.viewports || ({}) : ({})
    property var lastViewport: view && view.state ? view.state.viewport || null : null
    function switchInterval(iv) {
        if (iv === interval || intervalChoices.indexOf(iv) < 0) return
        const vps = Object.assign({}, viewports)
        if (lastViewport) vps[interval] = lastViewport
        const patch = { interval: iv, viewports: vps }
        if (!locked) patch.viewport = vps[iv] || null
        const r = JSON.parse(session.savePanelState(periodId, rowId, side, JSON.stringify(patch)))
        if (!r.ok) { win.toast(r.error); return }
        viewports = vps
        interval = iv
        lastViewport = vps[iv] || null
        loadBars()
        // the state as saved now: drawings made since the page loaded are in it, not in `view`
        const rv = JSON.parse(session.rowView(periodId, rowId))
        const pv = rv.ok ? (side === "reveal" ? rv.data.reveal : rv.data.analysis) : null
        const fresh = pv && pv.state ? pv.state : view.state
        bridge.applyState(JSON.stringify(Object.assign({}, fresh, { interval: iv, viewports: vps, viewport: lastViewport })))
    }
    property int drawingCount: view && view.state && view.state.drawings ? view.state.drawings.length : 0
    readonly property QtObject host: bridge

    // Strategy-driven settings (spec 60): fixed pixels per pip, saved as a session override when
    // adjusted here. Re-read when a setting changes anywhere (settings dialog, another panel).
    property var bound: view ? view.bound || ({}) : ({})
    property var bindings: view ? view.bindings || ({}) : ({})
    onViewChanged: {
        bound = view ? view.bound || ({}) : ({}); bindings = view ? view.bindings || ({}) : ({}); pushScale()
        const st = view && view.state ? view.state : {}
        interval = st.interval || ""; viewports = st.viewports || ({}); lastViewport = st.viewport || null
    }
    readonly property real scaleFactor: viewOnly && referenceHeight > 60 ? Math.max(0.2, (height - 28) / (referenceHeight - 60)) : 1
    function pushScale() {
        if (!bridge.isReady) return
        bridge.setPriceScale(JSON.stringify({ px_per_pip: bound.px_per_pip || null, factor: scaleFactor,
                                              adjustable: !viewOnly && !!bindings.px_per_pip }))
    }
    onScaleFactorChanged: pushScale()
    function refreshBound() {
        const r = JSON.parse(session.boundSettings(periodId, rowId, side))
        if (!r.ok) return
        bound = r.data.bound
        bindings = r.data.bindings
        pushScale()
    }
    function binding(key) {
        const b = bindings[key] || ""
        const i = b.lastIndexOf("/")
        return i < 0 ? null : { section: b.slice(0, i), key: b.slice(i + 1) }
    }
    Connections {
        target: prefs
        function onBoundChanged() { if (Object.keys(panel.bindings).length) panel.refreshBound() }
    }

    function setSetting(key, value) {
        const patch = {}
        patch[key] = value
        settings = Object.assign({}, settings, patch)
        session.savePanelSettings(rowId, side, JSON.stringify(patch))
        if (bridge.isReady) bridge.applySettings(JSON.stringify(settings))
    }
    function clearDrawings() {
        if (drawingCount === 0) return
        const n = drawingCount
        bridge.clearDrawings()
        win.toast(n + (n === 1 ? " drawing" : " drawings") + " cleared · " + platform.primaryModifier + "+Z to undo")
        web.forceActiveFocus()
    }

    // Following a pin (spec 50): bring the target into view and highlight it (queued until ready).
    property var pendingFocus: null
    function focusOn(target) {
        if (bridge.isReady) bridge.focusTarget(JSON.stringify(target))
        else pendingFocus = target
    }

    function pushAll() {
        pushScale()
        pushHighlights(true)
        bridge.setTheme(theme.chartThemeJson())
        bridge.applySettings(JSON.stringify(settings))
        bridge.setLocked(locked)
        loadBars()
        bridge.setCarried(JSON.stringify(view.carried || []))
        bridge.setImported(JSON.stringify(imported))
        bridge.applyState(JSON.stringify(view.state))
    }
    function useTool(kind) {
        bridge.setTool(bridge.activeTool === kind && kind !== "select" ? "select" : kind)
        web.forceActiveFocus()          // so Esc / Delete / Ctrl+Z reach the chart right away
    }

    QtObject {
        id: bridge
        WebChannel.id: "host"
        property bool isReady: false
        property string activeTool: "select"
        property bool hasSelection: false
        signal setBars(string json)
        signal setCarried(string json)
        signal setTool(string kind)
        signal deleteSelected()
        signal clearDrawings()
        signal undo()
        signal redo()
        signal applyState(string json)
        signal applySettings(string json)
        signal setTheme(string json)
        signal setLocked(bool value)
        signal focusTarget(string json)
        signal setPriceScale(string json)
        signal setHighlights(string json)
        signal setIcons(string json)
        signal setImported(string json)
        signal setMarkerIcon(string drawingId, string icon)

        function ready() {
            isReady = true
            panel.pushAll()
            if (panel.pendingFocus) { focusTarget(JSON.stringify(panel.pendingFocus)); panel.pendingFocus = null }
        }
        function pinRequested(json) {
            const pin = JSON.parse(json)
            markdown.requestPin(JSON.stringify(Object.assign(pin, { period: panel.periodId, row: panel.rowId, side: panel.side })))
        }
        function focusRefused(reason) { win.toast(reason) }
        // the page's cursor (CSS name), applied by the overlay MouseArea below
        function cursorChanged(css) { panel.pageCursor = panel.qtCursor(css) }
        // markers (spec 07)
        function iconsNeeded(json) { bridge.setIcons(icons.svgMap(json)) }
        function iconPickRequested(drawingId, icon) {
            win.iconPicker.pick(icon, chosen => { bridge.setIcons(icons.svgMap(JSON.stringify([chosen])))
                                                  bridge.setMarkerIcon(drawingId, chosen) })
        }
        function markerLinkRequested(name) {
            const r = JSON.parse(session.markerLink(panel.periodId, panel.rowId, panel.side, name))
            if (!r.ok) { win.toast(r.error); return }
            session.copyText(r.data)
            win.toast("Marker link copied: paste it into any note")
        }
        function priceScaleChanged(value) {
            const b = panel.binding("px_per_pip")
            if (!b) return
            const err = prefs.set(b.section, b.key, value, "session")
            if (err) win.toast(err)
        }
        function priceScaleReset() {
            const b = panel.binding("px_per_pip")
            if (!b) return
            prefs.reset(b.section, b.key, "session")
            win.toast("Price scale: back to your user setting")
        }
        function toolChanged(kind) { activeTool = kind }
        function selectionChanged(any) { hasSelection = any }
        function drawingsChanged(json) {
            if (panel.locked) return
            const list = JSON.parse(json)
            panel.drawingCount = list.length
            const r = JSON.parse(session.savePanelState(panel.periodId, panel.rowId, panel.side,
                                                        JSON.stringify({ drawings: list })))
            if (r && r.ok === false) win.toast("Couldn't save drawings: " + r.error)
        }
        function viewportChanged(json) {
            panel.lastViewport = JSON.parse(json)
            if (!panel.locked)
                session.savePanelState(panel.periodId, panel.rowId, panel.side,
                                       JSON.stringify({ viewport: JSON.parse(json) }))
        }
    }

    Connections {
        target: theme
        function onChanged() { if (bridge.isReady) bridge.setTheme(theme.chartThemeJson()) }
    }
    onLockedChanged: if (bridge.isReady) bridge.setLocked(locked)

    // Drawing tools: a thin strip on the left (hidden when the panel is locked).
    ChartToolStrip {
        id: tools
        visible: !panel.locked
        width: visible ? 32 : 0
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 1 }
        panel: panel
    }

    WebEngineView {
        id: web
        anchors { top: parent.top; bottom: parent.bottom; right: parent.right; left: tools.right; margins: 1 }
        // Transparent on purpose: with an opaque colour, Qt draws the web frame without blending,
        // so while Chromium catches up after a resize the not-yet-painted strip is written as
        // see-through pixels (the desktop shows through the alpha window). Transparent makes the
        // frame blend, and the strip shows this panel's own background. The page body paints the
        // theme colour itself (chart.js setTheme).
        backgroundColor: "transparent"
        url: assetsUrl + "chart/index.html"
        webChannel: WebChannel { registeredObjects: [bridge] }
        settings.localContentCanAccessFileUrls: true
        settings.localContentCanAccessRemoteUrls: false
        settings.showScrollBars: false
        onJavaScriptConsoleMessage: (level, message, line, source) => {
            if (level >= WebEngineView.WarningMessageLevel) console.warn("chart:", message, source + ":" + line)
        }
    }

    // Page cursor -> Qt cursor (WebEngine in QML doesn't apply page cursors itself; spec 11, "Cursors").
    property int pageCursor: Qt.ArrowCursor
    function qtCursor(css) {
        switch (css) {
        case "crosshair": return Qt.CrossCursor
        case "pointer": return Qt.PointingHandCursor
        case "move": case "all-scroll": return Qt.SizeAllCursor
        case "grab": return Qt.OpenHandCursor
        case "grabbing": return Qt.ClosedHandCursor
        case "ew-resize": case "col-resize": case "e-resize": case "w-resize": return Qt.SizeHorCursor
        case "ns-resize": case "row-resize": case "n-resize": case "s-resize": return Qt.SizeVerCursor
        case "nwse-resize": case "nw-resize": case "se-resize": return Qt.SizeFDiagCursor
        case "nesw-resize": case "ne-resize": case "sw-resize": return Qt.SizeBDiagCursor
        case "text": return Qt.IBeamCursor
        case "not-allowed": return Qt.ForbiddenCursor
        case "wait": case "progress": return Qt.BusyCursor
        case "none": return Qt.BlankCursor
        default: return Qt.ArrowCursor
        }
    }

    // The page scrolls with the wheel; the chart only zooms with Ctrl+wheel or once clicked.
    // Also carries the page's cursor: it's above the web view and passes hover and clicks through.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.NoButton
        hoverEnabled: false
        cursorShape: panel.pageCursor
        onWheel: wheel => {
            if (web.activeFocus || (wheel.modifiers & Qt.ControlModifier) || !panel.flickable) {
                wheel.accepted = false
                return
            }
            const f = panel.flickable
            f.contentY = Math.max(0, Math.min(f.contentHeight - f.height, f.contentY - wheel.angleDelta.y))
        }
    }

    // focus ring
    Rectangle {
        anchors.fill: parent
        radius: parent.radius
        color: "transparent"
        border.width: web.activeFocus ? 1 : 0
        border.color: theme.c.accent
    }
    Row {
        visible: panel.locked && !panel.viewOnly && panel.side === "analysis"
        anchors.top: parent.top
        anchors.left: web.left
        anchors.margins: 8
        spacing: 4
        z: 2
        Icon { name: "lock"; size: 12; color: theme.c.textMuted; anchors.verticalCenter: parent.verticalCenter }
        AppLabel { text: "as at reveal"; level: "caption"; anchors.verticalCenter: parent.verticalCenter }
    }

    // ---- timeframe and baseline switches (spec 21), left of the earlier-drawings button
    component Seg: AbstractButton {
        id: seg
        property bool on: false
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        implicitHeight: 20
        implicitWidth: segText.implicitWidth + 12
        background: Rectangle {
            radius: 4
            color: seg.on ? theme.c.accentSoft : seg.hovered ? theme.c.surfaceHover : "transparent"
        }
        contentItem: AppLabel {
            id: segText
            text: seg.text
            level: "caption"
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            color: seg.on ? theme.c.accent : theme.c.textMuted
            font.weight: seg.on ? Font.DemiBold : Font.Normal
        }
    }
    Row {
        id: switchBar
        objectName: "chartSwitches"
        z: 3
        visible: !panel.viewOnly && (panel.intervalChoices.length > 1 || panel.multiSeries)
        spacing: 6
        anchors { top: parent.top; right: importBtn.visible ? importBtn.left : parent.right; topMargin: 7
                  rightMargin: importBtn.visible ? 6 : 78 }
        Rectangle {
            visible: panel.multiSeries
            implicitWidth: baseRow.implicitWidth + 4; implicitHeight: 24; radius: 6
            color: Qt.alpha(theme.c.surface, 0.9); border.color: theme.c.border
            Row {
                id: baseRow
                anchors.centerIn: parent
                spacing: 1
                Repeater {
                    model: [{ v: "week", l: "Week" }, { v: "view", l: "View" }]
                    delegate: Seg {
                        required property var modelData
                        text: modelData.l
                        on: (panel.settings.baseline || "week") === modelData.v
                        onClicked: panel.setSetting("baseline", modelData.v)
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: modelData.v === "week" ? "Lines start at 0% at the start of the analysis week"
                                                              : "Lines start at 0% at the left edge of the view"
                    }
                }
            }
        }
        Rectangle {
            visible: panel.intervalChoices.length > 1
            implicitWidth: ivRow.implicitWidth + 4; implicitHeight: 24; radius: 6
            color: Qt.alpha(theme.c.surface, 0.9); border.color: theme.c.border
            Row {
                id: ivRow
                anchors.centerIn: parent
                spacing: 1
                Repeater {
                    model: panel.intervalChoices
                    delegate: Seg {
                        required property var modelData
                        objectName: "interval-" + modelData
                        text: modelData
                        on: panel.interval === modelData
                        onClicked: panel.switchInterval(modelData)
                    }
                }
            }
        }
    }

    // ---- earlier drawings (spec 11): top-right button + popover
    AbstractButton {
        id: importBtn
        objectName: "importButton"
        visible: !panel.viewOnly && panel.imports.periods !== undefined
        z: 3
        anchors { top: parent.top; right: parent.right; topMargin: 7; rightMargin: 78 }   // left of the price axis
        implicitHeight: 22
        implicitWidth: importRow.implicitWidth + 12
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        onClicked: importPopup.opened ? importPopup.close() : importPopup.open()
        opacity: hovered || importPopup.opened || panel.imports.periods > 0 ? 1 : 0.55
        background: Rectangle {
            radius: height / 2
            color: importBtn.hovered || importPopup.opened ? theme.c.surfaceHover : Qt.alpha(theme.c.surface, 0.85)
            border.color: panel.imports.override ? theme.c.accent : theme.c.border
        }
        contentItem: Row {
            id: importRow
            spacing: 4
            leftPadding: 6
            Icon { name: "history"; size: 13; color: theme.c.textMuted; anchors.verticalCenter: parent.verticalCenter }
            AppLabel {
                text: panel.imports.periods || 0
                level: "caption"
                color: panel.imports.override ? theme.c.accent : theme.c.textMuted
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        ToolTip.visible: hovered && !importPopup.opened
        ToolTip.delay: 500
        ToolTip.text: panel.imports.periods > 0
            ? "Showing drawings from the previous " + (panel.imports.periods === 1 ? "period" : panel.imports.periods + " periods")
              + (panel.imports.override ? " (this period)" : " (row default)")
            : "Earlier periods' drawings are hidden"

        Popup {
            id: importPopup
            y: importBtn.height + 6
            x: importBtn.width - width
            width: 330
            padding: 12
            background: Rectangle { radius: theme.radius.md; color: theme.c.surface; border.color: theme.c.borderStrong }
            contentItem: ColumnLayout {
                spacing: 8
                AppLabel { text: "Earlier drawings"; font.weight: Font.DemiBold }
                AppLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "caption"
                    text: "Read-only copies of this row's drawings from earlier periods. Never saved here; "
                          + "right-click one to copy it into this period."
                }
                RowLayout {
                    spacing: 6
                    AppLabel { text: "Previous"; level: "muted" }
                    IconButton {
                        iconName: "minus"; iconSize: 12; implicitWidth: 24; implicitHeight: 24
                        enabled: panel.imports.periods > 0
                        onClicked: panel.setImportOverride(Math.max(0, panel.imports.periods - 1))
                    }
                    AppLabel {
                        text: panel.imports.periods || 0
                        font.family: theme.fonts.mono
                        horizontalAlignment: Text.AlignHCenter
                        Layout.preferredWidth: 22
                    }
                    IconButton {
                        iconName: "plus"; iconSize: 12; implicitWidth: 24; implicitHeight: 24
                        enabled: panel.imports.periods < 20
                        onClicked: panel.setImportOverride(Math.min(20, (panel.imports.periods || 0) + 1))
                    }
                    AppLabel { text: panel.imports.periods === 1 ? "period" : "periods"; level: "muted" }
                }
                AppLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "caption"
                    color: theme.c.textFaint
                    text: !panel.imports.sources ? "" : panel.imports.sources.length
                        ? panel.imported.length + (panel.imported.length === 1 ? " drawing from " : " drawings from ")
                          + panel.imports.sources.map(x => x.label).join(", ")
                        : panel.imports.periods > 0 ? "No earlier analyzed periods yet" : ""
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: theme.c.border }
                AppLabel {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "caption"
                    text: panel.imports.override
                        ? "This period uses its own number. Row default: " + panel.imports.row_default
                        : "Using the row default (" + panel.imports.row_default + "), shared by every period of this row"
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    AppButton {
                        visible: panel.imports.override
                        text: "Use row default"
                        subtle: true
                        onClicked: panel.setImportOverride(null)
                    }
                    AppButton {
                        visible: panel.imports.override && panel.imports.periods !== panel.imports.row_default
                        text: "Make " + panel.imports.periods + " the default"
                        subtle: true
                        onClicked: { const n = panel.imports.periods; panel.setImportOverride(null); panel.setImportDefault(n) }
                    }
                }
                AppSwitch {
                    text: "Include reveal-chart drawings"
                    checked: !!panel.imports.with_reveal
                    onToggled: { panel.setSetting("import_reveal", checked); panel.refreshImports() }
                }
            }
        }
    }

    Rectangle {
        visible: panel.dataError !== ""
        anchors.centerIn: parent
        width: Math.min(parent.width - 40, errText.implicitWidth + 28)
        height: errText.implicitHeight + 18
        radius: theme.radius.md
        color: theme.c.surface
        border.color: theme.c.warning
        z: 20
        AppLabel {
            id: errText
            anchors.centerIn: parent
            width: Math.min(implicitWidth, panel.width - 68)
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            text: panel.dataError
            level: "muted"
        }
    }
}
