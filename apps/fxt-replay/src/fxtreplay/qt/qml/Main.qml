import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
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
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.preferences }
            AppMenuSeparator {}
            Action { text: "&Close session"; shortcut: "Ctrl+W"; enabled: root.inSession && win.modalStack.length === 0; onTriggered: home.closeSession() }
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.quit }
        }
        AppMenu {
            title: "Plugins"                 // no Alt letters here either: the charts use them
            Action { text: "&New indicator…"; enabled: win.modalStack.length === 0; onTriggered: indicatorDialog.start() }
            Action { text: "&Reload plugins"; shortcut: "F5"; enabled: win.modalStack.length === 0; onTriggered: home.reloadPlugins() }
            Action { text: "&Open plugins folder"; onTriggered: home.openPluginsFolder() }
        }
        AppMenu {
            title: "View"
            AppMenuItem { action: win.actions.messages }
            AppMenuItem { action: win.actions.fullScreen }
            AppMenuItem { action: win.actions.theme }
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
            objectName: "fetching"
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            level: "caption"
            color: theme.c.accent
            text: root.inSession ? home.current.fetching : ""
        }
        NotedLabel {
            anchors.verticalCenter: parent.verticalCenter
            level: "caption"
            parts: root.inSession ? home.currentSources : []
            prefix: root.inSession ? "" : home.sessions.length + (home.sessions.length === 1 ? " session" : " sessions")
        }
    }
    function homeClicked() { if (win.modalStack.length === 0) home.closeSession() }

    Component.onCompleted: if (home.warning) win.toast(home.warning, "warning")

    Connections {
        target: home
        function onMessage(text) { win.toast(text) }
        function onProblem(text) { win.toast(text, "warning") }
        function onCurrentChanged() {
            // The session is handed over once, so nothing is left bound to it while the screen closes.
            if (home.current) screen.setSource("SessionScreen.qml", { session: home.current })
            else screen.setSource("")
        }
    }

    DownloadBar { id: downloadBar; anchors { left: parent.left; right: parent.right; top: parent.top } }
    HomeScreen { id: homeScreen; anchors { fill: parent; topMargin: downloadBar.height } visible: !root.inSession }
    Modal {
        id: indicatorDialog
        property string problem: ""
        function start() { problem = ""; indicatorName.text = ""; open(); indicatorName.forceActiveFocus() }
        function make() {
            problem = home.newIndicator(indicatorName.text)
            if (!problem) close()
        }
        title: "New indicator"
        width: Math.min(460, parent ? parent.width - 80 : 460)
        AppLabel {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "muted"
            text: "This writes a working example to your plugins folder and opens it. Change it as you like, then press F5 here."
        }
        AppTextField { id: indicatorName; objectName: "indicatorName"; Layout.fillWidth: true; placeholderText: "Its name"; onAccepted: indicatorDialog.make() }
        AppLabel { visible: text !== ""; text: indicatorDialog.problem; color: theme.c.negative; Layout.fillWidth: true; wrapMode: Text.Wrap }
        footer: [
            Item { Layout.fillWidth: true },
            AppButton { text: "Cancel"; subtle: true; onClicked: indicatorDialog.close() },
            AppButton { objectName: "makeIndicator"; text: "Create"; primary: true; onClicked: indicatorDialog.make() }
        ]
    }
    Loader { id: screen; objectName: "sessionLoader"; anchors.fill: parent }
}
