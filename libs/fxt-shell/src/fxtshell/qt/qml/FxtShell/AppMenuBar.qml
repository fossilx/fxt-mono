import QtQuick
import QtQuick.Controls.Basic

// The application menu. Give the content's root item an `appMenu` property holding one of these:
//
//     property Component appMenu: AppMenuBar {
//         AppMenu {
//             title: "&File"
//             Action { text: "&Open…"; shortcut: "Ctrl+O"; onTriggered: … }
//             AppMenuSeparator {}
//             AppMenuItem { action: win.actions.quit }
//         }
//     }
//
// `&` marks the Alt key letter. Entries can be checkable, disabled, or a nested AppMenu.
MenuBar {
    id: bar
    spacing: 0
    padding: 0
    enabled: win.modalStack.length === 0
    background: null

    delegate: MenuBarItem {
        id: item
        implicitHeight: 26
        padding: 0
        leftPadding: 9
        rightPadding: 9
        hoverEnabled: true
        contentItem: AppLabel {
            text: item.text.replace(/&(.)/, "$1")
            color: item.highlighted || item.hovered ? theme.c.text : theme.c.textMuted
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: theme.radius.sm
            color: item.highlighted || item.hovered ? theme.c.surfaceHover : "transparent"
        }
    }
}
