import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtWebChannel
import QtWebEngine
import FxtShell

// One web view holds every chart (the page does the tiling). The replay bar below it is QML.
Item {
    id: root

    property Component statusBarContent: Item {
        AppLabel {
            anchors.verticalCenter: parent.verticalCenter
            text: charts.sourceName
            level: "caption"
        }
    }

    Connections {
        target: charts
        function onFailed(text) { win.toast(text) }
        function onCursorShapeChanged(css) { cursorArea.cursorShape = root.qtCursor(css) }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            WebEngineView {
                id: web
                objectName: "chartView"
                anchors.fill: parent
                focus: true
                // Transparent on purpose: an opaque color makes Qt draw the frame without blending, and
                // the strip not yet painted after a resize shows the desktop through the window.
                backgroundColor: "transparent"
                url: chartPageUrl
                webChannel: WebChannel { id: channel }
                settings.localContentCanAccessFileUrls: true
                settings.localContentCanAccessRemoteUrls: false
                settings.javascriptCanAccessClipboard: true
                Component.onCompleted: channel.registerObject("host", charts)
                onContextMenuRequested: request => request.accepted = true       // the page has its own menus
                onNewWindowRequested: request => Qt.openUrlExternally(request.requestedUrl)
                onNavigationRequested: request => {
                    if (request.url.toString() === chartPageUrl.toString()) return
                    request.reject()
                    if (request.navigationType === WebEngineNavigationRequest.LinkClickedNavigation)
                        Qt.openUrlExternally(request.url)
                }
                onJavaScriptConsoleMessage: (level, message, line, source) => {
                    if (level >= WebEngineView.WarningMessageLevel) console.warn("charts page:", message, source + ":" + line)
                }
                onRenderProcessTerminated: (status, code) => {
                    if (status === WebEngineView.NormalTerminationStatus) return
                    charts.pause()
                    win.toast("The chart view stopped and was reloaded")
                    Qt.callLater(web.reload)
                }
            }
            Connections {
                target: web.profile
                function onDownloadRequested(download) {                         // the camera button's PNG
                    download.accept()
                    win.toast("Saved to " + download.downloadDirectory)
                }
            }
            // Qt doesn't apply a page's mouse cursor in QML, so the page reports it.
            MouseArea {
                id: cursorArea
                anchors.fill: parent
                acceptedButtons: Qt.NoButton
                onWheel: wheel => wheel.accepted = false
            }
        }

        ReplayBar { Layout.fillWidth: true }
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
