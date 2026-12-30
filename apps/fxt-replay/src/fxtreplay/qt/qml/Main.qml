import QtQuick
import QtQuick.Controls.Basic
import FxtShell

// Shows the home screen, or the open session.
Item {
    id: root
    readonly property bool inSession: home.current !== null
    property string windowTitle: inSession ? home.current.name : ""
    property Component appMenu: AppMenuBar {
        AppMenu {
            title: "&File"
            Action { text: "&New session…"; shortcut: "Ctrl+N"; enabled: win.modalStack.length === 0; onTriggered: homeScreen.newSession() }
            Action { text: "&Reference symbols…"; enabled: root.inSession && win.modalStack.length === 0; onTriggered: homeScreen.changeSymbols(home.current.slug) }
            Action { text: "&Close session"; shortcut: "Ctrl+W"; enabled: root.inSession && win.modalStack.length === 0; onTriggered: home.closeSession() }
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.preferences }
            AppMenuItem { action: win.actions.quit }
        }
        AppMenu {
            title: "Help"                    // no Alt letter: Alt+H draws a horizontal line on a chart
            Action { text: "&Keyboard shortcuts"; enabled: root.inSession; onTriggered: screen.item.showShortcuts() }
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.about }
        }
    }
    property Component titleBarContent: Item {
        AppLabel { anchors.verticalCenter: parent.verticalCenter; text: root.windowTitle; level: "muted" }
    }
    property Component statusBarContent: Item {
        AppLabel {
            anchors.verticalCenter: parent.verticalCenter
            level: "caption"
            text: root.inSession ? home.current.sourceName : home.sessions.length + (home.sessions.length === 1 ? " session" : " sessions")
        }
    }
    function homeClicked() { if (win.modalStack.length === 0) home.closeSession() }

    Component.onCompleted: if (home.warning) win.toast(home.warning)

    Connections {
        target: home
        function onMessage(text) { win.toast(text) }
        function onCurrentChanged() {
            // The session is handed over once, so nothing is left bound to it while the screen closes.
            if (home.current) screen.setSource("SessionScreen.qml", { session: home.current })
            else screen.setSource("")
        }
    }

    DownloadBar { id: downloadBar; anchors { left: parent.left; right: parent.right; top: parent.top } }
    HomeScreen { id: homeScreen; anchors { fill: parent; topMargin: downloadBar.height } visible: !root.inSession }
    Loader { id: screen; objectName: "sessionLoader"; anchors.fill: parent }
}
