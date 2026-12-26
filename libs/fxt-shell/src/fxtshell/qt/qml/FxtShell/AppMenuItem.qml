import QtQuick
import QtQuick.Controls.Basic

// A menu entry: check mark, text, shortcut, and an arrow when it opens a nested menu.
MenuItem {
    id: item
    implicitHeight: 28
    implicitWidth: 28 + label.implicitWidth + (keys.text ? keys.implicitWidth + 28 : 0) + (subMenu ? 24 : 0) + 12
    padding: 0
    hoverEnabled: true
    opacity: enabled ? 1 : 0.45

    contentItem: Item {
        AppLabel {
            id: label
            x: 28
            anchors.verticalCenter: parent.verticalCenter
            text: item.text.replace(/&(.)/, "$1")
        }
        AppLabel {
            id: keys
            anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
            text: shortcut.nativeText
            level: "caption"
        }
    }
    // only turns the key sequence into this system's way of writing it
    Shortcut { id: shortcut; enabled: false; sequence: item.action && item.action.shortcut ? item.action.shortcut : "" }

    indicator: Icon {
        x: 8
        anchors.verticalCenter: parent.verticalCenter
        visible: item.checkable && item.checked
        name: "check"
        size: 13
        color: theme.c.accent
    }
    arrow: Icon {
        x: item.width - width - 8
        anchors.verticalCenter: parent.verticalCenter
        visible: item.subMenu !== null
        name: "chevron-right"
        size: 13
    }
    background: Rectangle {
        radius: theme.radius.sm
        color: item.highlighted && item.enabled ? theme.c.surfaceHover : "transparent"
    }
}
