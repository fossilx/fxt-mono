import QtQuick
import QtWebChannel
import QtWebEngine

// A grid of charts. `model` is a ChartModel from Python; it carries everything else (data, lines,
// saved layout). Needs fxt-shell's `theme`, and ShellApp(web_engine=True).
//
//     ChartWorkspace { model: charts; onMessage: text => win.toast(text) }
Item {
    id: root
    required property var model
    signal message(string text, string level)    // level: "info" | "warning". errors and notices worth showing the user
    signal crashed()                         // the web view died and is loading again

    // The list of keyboard shortcuts (also "?" on a chart), for the app's Help menu. It includes the
    // ones the app added with add_shortcut.
    function showShortcuts() {
        web.forceActiveFocus()               // so Escape closes it
        model.event("shortcuts", "{}")
    }

    Component.onCompleted: {
        model.setTheme(theme.webJson())
        channel.registerObject("host", model)
        web.url = model.pageUrl
    }

    Connections {
        target: theme
        function onChanged() { root.model.setTheme(theme.webJson()) }
    }
    Connections {
        target: root.model
        function onPageSaved() { web.reload() }
        function onFailed(text) { root.message(text, "warning") }
        function onCursorShapeChanged(css) { cursorArea.cursorShape = root.qtCursor(css) }
    }

    WebEngineView {
        id: web
        objectName: "chartView"
        anchors.fill: parent
        focus: true
        // Transparent on purpose: an opaque color makes Qt draw the frame without blending, and
        // the strip not yet painted after a resize shows the desktop through the window.
        backgroundColor: "transparent"
        webChannel: WebChannel { id: channel }
        settings.localContentCanAccessFileUrls: true
        settings.localContentCanAccessRemoteUrls: false
        settings.javascriptCanAccessClipboard: true
        onContextMenuRequested: request => request.accepted = true       // the page has its own menus
        onNewWindowRequested: request => Qt.openUrlExternally(request.requestedUrl)
        onNavigationRequested: request => {
            if (request.url.toString() === root.model.pageUrl.toString()) return
            request.reject()
            if (request.navigationType === WebEngineNavigationRequest.LinkClickedNavigation)
                Qt.openUrlExternally(request.url)
        }
        onJavaScriptConsoleMessage: (level, message, line, source) => {
            if (level >= WebEngineView.WarningMessageLevel) console.warn("charts page:", message, source + ":" + line)
        }
        onRenderProcessTerminated: (status, code) => {
            if (status === WebEngineView.NormalTerminationStatus) return
            root.crashed()
            root.message("The chart view stopped and was reloaded", "warning")
            Qt.callLater(web.reload)
        }
    }
    Connections {
        target: web.profile
        function onDownloadRequested(download) {                         // the camera button's PNG
            download.accept()
            root.message("Saved to " + download.downloadDirectory, "info")
        }
    }
    // Qt doesn't apply a page's mouse cursor in QML, so the page reports it.
    MouseArea {
        id: cursorArea
        anchors.fill: parent
        acceptedButtons: Qt.NoButton
        onWheel: wheel => wheel.accepted = false
    }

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
        case "none": return Qt.BlankCursor
        default: return Qt.ArrowCursor
        }
    }
}
