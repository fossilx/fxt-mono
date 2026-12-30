import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// A part of the sidebar that folds.
ColumnLayout {
    id: panel
    property string title: ""
    property string note: ""                 // shown at the right of the title
    property bool open: true
    default property alias body: area.data

    Layout.fillWidth: true
    spacing: 0

    AbstractButton {
        Layout.fillWidth: true
        implicitHeight: 34
        focusPolicy: Qt.NoFocus
        hoverEnabled: true
        onClicked: panel.open = !panel.open
        background: Rectangle { color: parent.hovered ? theme.c.surfaceHover : "transparent" }
        contentItem: RowLayout {
            spacing: 6
            Icon { name: panel.open ? "chevron-down" : "chevron-right"; size: 13; Layout.leftMargin: 10 }
            AppLabel { text: panel.title; font.weight: Font.DemiBold }
            AppLabel { text: panel.note; level: "caption"; Layout.fillWidth: true; horizontalAlignment: Text.AlignRight; Layout.rightMargin: 14 }
        }
    }
    ColumnLayout {
        id: area
        visible: panel.open
        Layout.fillWidth: true
        Layout.leftMargin: 14
        Layout.rightMargin: 14
        Layout.bottomMargin: 12
        spacing: 8
    }
    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: theme.c.border }
}
