import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

Rectangle {
    id: bar
    property var window
    signal themeClicked()
    signal settingsClicked()

    readonly property bool buttonsLeft: platform.buttonSide === "left"     // decided by the platform profile
    readonly property var info: session.isOpen ? JSON.parse(session.infoJson) : null

    implicitHeight: 38
    color: theme.c.titleBar
    // `clip` on the frame doesn't follow its radius, so round our own top corners to match.
    topLeftRadius: Math.max(0, win.frameRadius - 1)
    topRightRadius: Math.max(0, win.frameRadius - 1)

    // Drag the window from any empty part of the bar; double-click toggles maximize.
    DragHandler {
        target: null
        onActiveChanged: if (active) bar.window.startSystemMove()
    }
    TapHandler {
        acceptedButtons: Qt.LeftButton
        onDoubleTapped: bar.window.toggleMaximize()
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 10
        spacing: 6

        WindowButtons {
            visible: bar.buttonsLeft
            window: bar.window
            style: platform.windowButtons
            Layout.alignment: Qt.AlignVCenter
        }

        // app mark + name (click returns home)
        AbstractButton {
            id: home
            Layout.alignment: Qt.AlignVCenter
            hoverEnabled: true
            focusPolicy: Qt.NoFocus
            onClicked: session.close()
            implicitWidth: homeRow.implicitWidth + 12
            implicitHeight: 26
            background: Rectangle { radius: theme.radius.sm; color: home.hovered ? theme.c.surfaceHover : "transparent" }
            contentItem: Row {
                id: homeRow
                spacing: 8
                leftPadding: 6
                Rectangle {
                    width: 14; height: 14; radius: 4
                    anchors.verticalCenter: parent.verticalCenter
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: theme.c.accent }
                        GradientStop { position: 1; color: theme.c.positive }
                    }
                }
                AppLabel {
                    text: "fxt-journal"
                    font.weight: Font.DemiBold
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }

        AppLabel {
            visible: bar.info !== null
            text: bar.info ? "›   " + bar.info.name + "   ·   " + bar.info.strategy_name : ""
            level: "muted"
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
        }
        Item { visible: bar.info === null; Layout.fillWidth: true }

        AbstractButton {
            id: themeBtn
            Layout.alignment: Qt.AlignVCenter
            hoverEnabled: true
            focusPolicy: Qt.NoFocus
            onClicked: bar.themeClicked()
            implicitHeight: 26
            implicitWidth: themeRow.implicitWidth + 16
            background: Rectangle { radius: theme.radius.sm; color: themeBtn.hovered ? theme.c.surfaceHover : "transparent" }
            contentItem: Row {
                id: themeRow
                spacing: 6
                leftPadding: 8
                Repeater {
                    model: [theme.c.bg, theme.c.accent, theme.c.positive]
                    Rectangle {
                        required property var modelData
                        width: 10; height: 10; radius: 5
                        color: modelData
                        border.color: theme.c.borderStrong
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                AppLabel { text: "Theme"; level: "muted"; anchors.verticalCenter: parent.verticalCenter }
                Icon { name: "chevron-down"; size: 12; color: theme.c.textMuted; anchors.verticalCenter: parent.verticalCenter }
            }
        }
        IconButton {
            iconName: "settings"
            iconSize: 20                          // 4px larger than the standard 16px icons
            implicitWidth: 32
            implicitHeight: 32
            tip: "Settings (Ctrl+,)"
            Layout.alignment: Qt.AlignVCenter
            onClicked: bar.settingsClicked()
        }
        Item { width: 4 }
        WindowButtons {
            visible: !bar.buttonsLeft
            window: bar.window
            style: platform.windowButtons
            cornerRadius: bar.topRightRadius
            Layout.alignment: Qt.AlignTop
        }
    }


    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.c.border }
}
