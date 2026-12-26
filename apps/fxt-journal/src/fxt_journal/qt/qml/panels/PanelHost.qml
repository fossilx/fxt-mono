import QtQuick

// Loads the renderer a plugin registered for the panel's type (spec 60) and keeps the common
// panel properties bound. The core panels (chart, table) come from the bundled "core-panels" plugin.
Loader {
    id: panelHost
    property string periodId
    property string rowId
    property string side
    property var view
    property var flickable
    property bool viewOnly: false
    property real referenceHeight: 0       // optional: the full row's height (summary cells)
    property var highlights: []            // optional: address highlights for this panel (spec 07)

    function focusOn(target) { if (item && item.focusOn) item.focusOn(target) }

    readonly property string rendererUrl: view ? plugins.rendererUrl(view.type) : ""
    // initial properties go in with the source, so the renderer has them before Component.onCompleted
    function reload() {
        if (!rendererUrl) { source = ""; return }
        setSource(rendererUrl, { periodId: periodId, rowId: rowId, side: side, view: view,
                                 flickable: flickable, viewOnly: viewOnly })
    }
    // drop the renderer and build it again from the current view (e.g. after the panel changed elsewhere)
    function rebuild() { source = ""; reload() }
    onRendererUrlChanged: reload()
    Component.onCompleted: reload()
    onLoaded: {
        item.periodId = Qt.binding(() => panelHost.periodId)
        item.rowId = Qt.binding(() => panelHost.rowId)
        item.side = Qt.binding(() => panelHost.side)
        item.view = Qt.binding(() => panelHost.view)
        item.flickable = Qt.binding(() => panelHost.flickable)
        item.viewOnly = Qt.binding(() => panelHost.viewOnly)
        if ("referenceHeight" in item) item.referenceHeight = Qt.binding(() => panelHost.referenceHeight)
        if ("highlights" in item) item.highlights = Qt.binding(() => panelHost.highlights)
    }

    // no renderer for this type (its plugin is missing or disabled)
    Rectangle {
        visible: panelHost.view !== null && panelHost.view !== undefined && panelHost.rendererUrl === ""
        anchors.fill: parent
        color: theme.c.surfaceAlt
        radius: theme.radius.md
        Text {
            anchors.centerIn: parent
            width: parent.width - 24
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            color: theme.c.textMuted
            font.family: theme.fonts.ui
            text: panelHost.view ? "No renderer for panel type '" + panelHost.view.type + "'. Is its plugin installed and enabled?" : ""
        }
    }
}
