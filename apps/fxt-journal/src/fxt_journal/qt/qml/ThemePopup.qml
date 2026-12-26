import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// Theme switcher: hover previews live, click selects, Esc/outside click restores.
Popup {
    id: pop
    parent: Overlay.overlay
    x: parent ? parent.width - width - 110 : 0
    y: 46
    width: 280
    padding: 6
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    property bool chosen: false

    onAboutToShow: { chosen = false; theme.reload() }
    onClosed: if (!chosen) theme.endPreview()

    background: Rectangle {
        radius: theme.radius.lg
        color: theme.c.surface
        border.color: theme.c.borderStrong
    }

    contentItem: ColumnLayout {
        spacing: 2
        Repeater {
            model: ["dark", "light"]
            delegate: ColumnLayout {
                id: group
                required property var modelData
                spacing: 2
                Layout.fillWidth: true
                AppLabel {
                    text: group.modelData === "dark" ? "Dark" : "Light"
                    level: "caption"
                    Layout.leftMargin: 8
                    Layout.topMargin: 6
                    Layout.bottomMargin: 2
                }
                Repeater {
                    model: theme.themes.filter(t => t.mode === group.modelData)
                    delegate: AbstractButton {
                        id: entry
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: 34
                        hoverEnabled: true
                        onHoveredChanged: if (hovered) theme.preview(modelData.id)
                        onClicked: { pop.chosen = true; theme.select(modelData.id); pop.close() }
                        background: Rectangle {
                            radius: theme.radius.md
                            color: entry.hovered ? theme.c.surfaceHover : "transparent"
                        }
                        contentItem: RowLayout {
                            spacing: 10
                            Row {
                                Layout.leftMargin: 8
                                spacing: 0
                                Repeater {
                                    model: entry.modelData.swatch
                                    Rectangle {
                                        required property var modelData
                                        required property int index
                                        width: 14; height: 18
                                        color: modelData
                                        radius: index === 0 || index === 4 ? 3 : 0
                                    }
                                }
                            }
                            AppLabel { text: entry.modelData.name; Layout.fillWidth: true }
                            Icon {
                                visible: entry.modelData.id === theme.themeId
                                name: "check"
                                size: 16
                                color: theme.c.accent
                                Layout.rightMargin: 8
                            }
                            AppLabel {
                                visible: entry.modelData.id !== theme.themeId && !entry.modelData.builtin
                                text: "custom"
                                level: "faint"
                                Layout.rightMargin: 8
                            }
                        }
                    }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: theme.c.border; Layout.topMargin: 4 }
        AppLabel {
            Layout.fillWidth: true
            Layout.margins: 8
            text: "Add themes as JSON files in:\n" + app.userThemeDir
            level: "faint"
            wrapMode: Text.WrapAnywhere
            font.pointSize: theme.fonts.uiSize * 0.85
        }
    }
}
