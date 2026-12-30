import QtQuick
import QtQuick.Layouts
import FxtShell

// A label above a control.
ColumnLayout {
    id: field
    property string label: ""
    property string hint: ""
    default property alias control: area.data
    Layout.fillWidth: true
    spacing: 4
    AppLabel { text: field.label; level: "caption"; visible: text !== "" }
    RowLayout { id: area; Layout.fillWidth: true; spacing: 8 }
    AppLabel { text: field.hint; level: "caption"; color: theme.c.textFaint; visible: text !== ""; Layout.fillWidth: true; wrapMode: Text.Wrap }
}
