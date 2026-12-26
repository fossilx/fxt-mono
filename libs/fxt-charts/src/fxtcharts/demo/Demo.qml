import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell
import FxtCharts

Item {
    property Component appMenu: AppMenuBar {
        AppMenu {
            title: "&File"
            AppMenuItem { action: win.actions.preferences }
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.quit }
        }
        AppMenu {
            title: "Help"                    // no Alt letter: Alt+H draws a horizontal line on a chart
            Action { text: "&Keyboard shortcuts"; onTriggered: workspace.showShortcuts() }
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.about }
        }
    }
    property Component statusBarContent: Item {
        AppLabel { anchors.verticalCenter: parent.verticalCenter; text: sourceName; level: "caption" }
    }

    Connections {
        target: ideas
        function onMessage(text) { win.toast(text) }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            ChartWorkspace {
                id: workspace
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: charts
                onMessage: text => win.toast(text)
                onCrashed: player.pause()
            }

            Rectangle {
                Layout.preferredWidth: 250
                Layout.fillHeight: true
                color: theme.c.surface
                Rectangle { width: 1; height: parent.height; color: theme.c.border }

                ColumnLayout {
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
                    spacing: 10

                    AppLabel { text: "Lines on " + charts.activeSymbol; level: "heading" }
                    AppLabel {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        level: "muted"
                        text: "Add a set of lines, then drag the stop or target on any chart of that symbol. Escape cancels a drag."
                    }
                    RowLayout {
                        spacing: 8
                        AppButton { text: "Long"; primary: true; onClicked: ideas.add(1) }
                        AppButton { text: "Short"; onClicked: ideas.add(-1) }
                    }

                    Repeater {
                        model: ideas.items
                        RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            AppLabel { text: modelData.symbol + "  " + modelData.side; Layout.fillWidth: true }
                            AppLabel { text: modelData.ratio; level: "muted"; font.family: theme.fonts.mono }
                            IconButton { iconName: "close"; tip: "Remove"; onClicked: ideas.remove(modelData.name) }
                        }
                    }

                    AppLabel { visible: ideas.log.length > 0; text: "Moves"; level: "heading"; Layout.topMargin: 8 }
                    Repeater {
                        model: ideas.log
                        AppLabel {
                            required property string modelData
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            level: "caption"
                            text: modelData
                        }
                    }
                }
            }
        }

        ReplayBar { Layout.fillWidth: true }
    }
}
