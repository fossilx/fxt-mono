import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// A closed trade in a list. Click it to look back at it.
AbstractButton {
    id: row
    property var t: ({})
    Layout.fillWidth: true
    focusPolicy: Qt.NoFocus
    hoverEnabled: true
    objectName: "closed" + t.id
    background: Rectangle {
        anchors { fill: parent; margins: -4 }
        radius: theme.radius.md
        color: row.hovered ? theme.c.surfaceHover : "transparent"
    }
    contentItem: ColumnLayout {
        spacing: 1
        RowLayout {
            Layout.fillWidth: true
            AppLabel { text: row.t.symbol + "  " + (row.t.side === "buy" ? "Buy" : "Sell"); Layout.fillWidth: true }
            AppLabel { visible: text !== ""; text: row.t.r || ""; level: "caption"; font.family: theme.fonts.mono }
            AppLabel {
                text: row.t.profit
                font.family: theme.fonts.mono
                color: row.t.sign > 0 ? theme.c.positive : row.t.sign < 0 ? theme.c.negative : theme.c.text
            }
        }
        AppLabel { text: row.t.at + "   " + row.t.size + "   " + row.t.reason; level: "caption"; Layout.fillWidth: true }
        AppLabel { visible: text !== ""; text: row.t.tags || ""; level: "caption"; color: theme.c.accent; Layout.fillWidth: true }
    }
}
