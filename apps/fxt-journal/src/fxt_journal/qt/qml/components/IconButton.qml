import QtQuick
import QtQuick.Controls.Basic

// Small square button showing a built-in vector icon (see Icon.qml). `active` gives it the accent look.
AbstractButton {
    id: control
    property string iconName: ""
    property bool active: false
    property real iconSize: 16
    property color iconColor: active ? theme.c.accent : (hovered ? theme.c.text : theme.c.textMuted)
    property string tip: ""

    implicitWidth: 28
    implicitHeight: 28
    hoverEnabled: true
    focusPolicy: Qt.NoFocus

    ToolTip.visible: tip !== "" && hovered
    ToolTip.delay: 600
    ToolTip.text: tip

    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: control.iconName
            size: control.iconSize
            color: control.iconColor
        }
    }
    background: Rectangle {
        radius: theme.radius.sm
        color: control.active ? theme.c.accentSoft : (control.hovered ? theme.c.surfaceHover : "transparent")
    }
}
