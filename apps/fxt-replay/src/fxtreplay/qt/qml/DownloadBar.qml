import QtQuick
import QtQuick.Layouts
import FxtShell

// At the top of the window while a session's prices are being fetched.
Rectangle {
    id: bar
    readonly property var d: home.download
    readonly property bool busy: d.session !== undefined
    visible: busy
    implicitHeight: busy ? 46 : 0
    color: theme.c.surface

    RowLayout {
        anchors { fill: parent; leftMargin: 16; rightMargin: 10; bottomMargin: 3 }
        spacing: 12
        AppLabel { text: bar.busy ? "Getting prices for " + bar.d.session : ""; font.weight: Font.DemiBold }
        AppLabel { objectName: "downloadText"; text: bar.d.text || ""; level: "muted"; Layout.fillWidth: true }
        AppLabel { text: Math.floor(100 * (bar.d.done || 0)) + "%"; font.family: theme.fonts.mono }
        AppButton { objectName: "stopDownload"; text: bar.d.stopping ? "Stopping…" : "Stop"; subtle: true; enabled: !bar.d.stopping; onClicked: home.stopDownload() }
    }
    Rectangle {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 3
        color: theme.c.surfaceAlt
        Rectangle {
            width: parent.width * (bar.d.done || 0)
            height: parent.height
            color: theme.c.accent
            Behavior on width { NumberAnimation { duration: 150 } }
        }
    }
}
