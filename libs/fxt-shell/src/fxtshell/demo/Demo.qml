import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

Item {
    id: demo
    readonly property var cfg: prefs.values.demo

    // ---- hooks the shell looks for (see ShellWindow.qml)
    property string windowTitle: "Counter " + counter.value
    property Component appMenu: AppMenuBar {
        AppMenu {
            title: "&File"
            Action { text: "&New window"; enabled: false }                    // a disabled entry
            Action { text: "&Save"; shortcut: "Ctrl+S"; onTriggered: win.toast("Saved") }
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.preferences }                   // the shell's own entries
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.quit }
        }
        AppMenu {
            title: "&Counter"
            Action { text: "&Add " + demo.cfg.step; shortcut: "Ctrl+Up"; onTriggered: counter.add(demo.cfg.step) }
            AppMenu {                                                         // a nested menu
                title: "Add &more"
                Action { text: "10"; onTriggered: counter.add(10) }
                Action { text: "50"; onTriggered: counter.add(50) }
                Action { text: "100"; onTriggered: counter.add(100) }
            }
            AppMenuSeparator {}
            Action { text: "&Clear"; enabled: counter.value !== 0; onTriggered: counter.clear() }
        }
        AppMenu {
            title: "&View"
            Action {                                                          // a check mark, saved as a setting
                text: "Theme &colors"
                checkable: true
                checked: demo.cfg.show_swatches
                onTriggered: {
                    prefs.set("demo", "show_swatches", checked)
                    checked = Qt.binding(() => demo.cfg.show_swatches)        // the click replaced the binding
                }
            }
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.theme }
            AppMenuItem { action: win.actions.messages }
            AppMenuItem { action: win.actions.fullScreen }
        }
        AppMenu {
            title: "&Help"
            Action { text: "Open &themes folder"; onTriggered: app.openThemeDir() }
            AppMenuSeparator {}
            AppMenuItem { action: win.actions.about }
        }
    }
    property Component titleBarContent: Item {
        AppLabel { x: 14; anchors.verticalCenter: parent.verticalCenter; text: "Components"; level: "faint" }
    }
    property Component statusBarContent: Item {
        AppLabel { anchors.verticalCenter: parent.verticalCenter; text: "Theme: " + theme.themeId; level: "caption" }
    }
    function homeClicked() { win.toast("The app decides what this does") }

    component Card: Rectangle {
        default property alias body: col.data
        property string heading
        Layout.fillWidth: true
        implicitHeight: col.implicitHeight + 32
        radius: theme.radius.lg
        color: theme.c.surface
        border.color: theme.c.border
        ColumnLayout {
            id: col
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
            spacing: 12
            AppLabel { text: heading; level: "heading" }
        }
    }

    Flickable {
        anchors.fill: parent
        contentHeight: page.implicitHeight + 48
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        ColumnLayout {
            id: page
            x: 24; y: 24
            width: parent.width - 48
            spacing: 16

            AppLabel { text: demo.cfg.greeting; level: "title"; Layout.fillWidth: true }

            Card {
                heading: "Python object"
                RowLayout {
                    spacing: 10
                    Rectangle {
                        width: 4; height: 28; radius: 2
                        color: theme.c[demo.cfg.accent]
                    }
                    AppLabel { text: counter.value; level: "title"; font.family: theme.fonts.mono; Layout.minimumWidth: 70 }
                    AppButton { text: "Add " + demo.cfg.step; primary: true; onClicked: counter.add(demo.cfg.step) }
                    AppButton { text: "Clear"; enabled: counter.value !== 0; onClicked: counter.clear() }
                }
            }

            Card {
                heading: "Controls"
                Flow {
                    Layout.fillWidth: true
                    spacing: 10
                    AppTextField { placeholderText: "Text field" }
                    AppComboBox { model: ["EURUSD", "GBPUSD", "USDJPY"] }
                    AppSpinBox { value: 20; to: 500 }
                    AppSwitch { text: "Switch"; checked: true }
                    IconButton { iconName: "chart-row"; tip: "Icon button" }
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 10
                    AppButton { text: "Open a dialog"; onClicked: dialog.open() }
                    AppButton { text: "Show a message"; onClicked: win.toast("Saved") }
                    AppButton { text: "Demo settings"; onClicked: win.openSettings("demo") }
                }
            }

            Card {
                visible: demo.cfg.show_swatches
                heading: "Theme colors"
                Flow {
                    Layout.fillWidth: true
                    spacing: 8
                    Repeater {
                        model: ["bg", "surface", "surfaceAlt", "border", "text", "textMuted", "accent",
                                "positive", "negative", "warning"]
                        Row {
                            required property string modelData
                            spacing: 6
                            rightPadding: 8
                            Rectangle {
                                width: 18; height: 18; radius: 4
                                color: theme.c[parent.modelData]
                                border.color: theme.c.borderStrong
                            }
                            AppLabel { text: parent.modelData; level: "caption"; anchors.verticalCenter: parent.verticalCenter }
                        }
                    }
                }
            }
        }
    }

    Modal {
        id: dialog
        objectName: "demoDialog"
        title: "A dialog"
        AppLabel {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "muted"
            text: "Dialogs dim the window's content. Escape or a click outside closes them."
        }
        footer: [
            Item { Layout.fillWidth: true },
            AppButton { text: "Close"; primary: true; onClicked: dialog.close() }
        ]
    }
}
