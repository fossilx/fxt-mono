import QtQuick
import QtQuick.Layouts

Rectangle {
    id: bar
    property Component extra: null           // the app's own status bar content

    implicitHeight: 26
    color: theme.c.titleBar
    bottomLeftRadius: Math.max(0, win.frameRadius - 1)
    bottomRightRadius: Math.max(0, win.frameRadius - 1)

    Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: theme.c.border }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        spacing: 16
        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            sourceComponent: bar.extra
        }
        AppLabel { text: "v" + app.version; level: "caption"; color: theme.c.textFaint }
    }
}
