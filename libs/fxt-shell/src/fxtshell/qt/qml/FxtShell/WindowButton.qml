import QtQuick
import QtQuick.Controls.Basic

// Minimize / maximize / restore / close, drawn with shapes so no glyph font is needed.
AbstractButton {
    id: control
    property string kind: "close"          // "minimize" | "maximize" | "restore" | "close"
    // Rounds the hover background where the button sits in a rounded window corner,
    // so the highlight never spills outside the window outline.
    property real topLeftRadius: 0
    property real topRightRadius: 0
    implicitWidth: 44
    implicitHeight: 38
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    readonly property color fg: kind === "close" && hovered ? theme.c.windowCloseHoverText : theme.c.textMuted

    background: Rectangle {
        topLeftRadius: control.topLeftRadius
        topRightRadius: control.topRightRadius
        color: control.kind === "close"
            ? (control.hovered ? theme.c.windowCloseHover : "transparent")
            : (control.hovered ? theme.c.surfaceHover : "transparent")
    }
    contentItem: Item {
        Rectangle {                                       // minimize: a line
            visible: control.kind === "minimize"
            anchors.centerIn: parent
            width: 10; height: 1; color: control.fg
        }
        Rectangle {                                       // maximize: a box
            visible: control.kind === "maximize"
            anchors.centerIn: parent
            width: 10; height: 10; color: "transparent"
            border.width: 1; border.color: control.fg
        }
        Item {                                            // restore: two boxes
            visible: control.kind === "restore"
            anchors.centerIn: parent
            width: 11; height: 11
            Rectangle { x: 2; y: 0; width: 8; height: 8; color: "transparent"; border.width: 1; border.color: control.fg }
            Rectangle { x: 0; y: 2; width: 8; height: 8; color: theme.c.titleBar; border.width: 1; border.color: control.fg }
        }
        Item {                                            // close: an X
            visible: control.kind === "close"
            anchors.centerIn: parent
            width: 12; height: 12
            Rectangle { anchors.centerIn: parent; width: 14; height: 1; rotation: 45; color: control.fg; antialiasing: true }
            Rectangle { anchors.centerIn: parent; width: 14; height: 1; rotation: -45; color: control.fg; antialiasing: true }
        }
    }
}
