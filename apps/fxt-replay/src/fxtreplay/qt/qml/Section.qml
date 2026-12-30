import QtQuick
import QtQuick.Layouts
import FxtShell

// A part of a form: a title with a line, and what belongs to it.
ColumnLayout {
    id: section
    property string title: ""
    property string note: ""
    Layout.fillWidth: true
    Layout.topMargin: 4
    spacing: 10

    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        AppLabel { text: section.title; font.weight: Font.DemiBold }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: theme.c.border }
        AppLabel { visible: text !== ""; text: section.note; level: "caption" }
    }
}
