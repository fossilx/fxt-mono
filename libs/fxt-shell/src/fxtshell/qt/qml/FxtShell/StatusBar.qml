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
        RowLayout {
            spacing: 4
            AppLabel { visible: messages.unread > 0; text: messages.unread; level: "caption"; color: theme.c.accent }
            IconButton {
                objectName: "toggleMessages"
                implicitWidth: 22
                implicitHeight: 22
                iconName: "console"
                iconSize: 14
                active: messages.open
                tip: "Messages (Ctrl+J)"
                onClicked: messages.open = !messages.open
            }
        }
        AppLabel { text: "v" + app.version; level: "caption"; color: theme.c.textFaint }
    }
}
