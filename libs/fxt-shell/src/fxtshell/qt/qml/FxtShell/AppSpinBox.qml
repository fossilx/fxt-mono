import QtQuick
import QtQuick.Controls.Basic

SpinBox {
    id: control
    font.family: theme.fonts.ui
    font.pointSize: theme.fonts.uiSize
    editable: true
    contentItem: TextInput {
        text: control.displayText
        font: control.font
        color: theme.c.text
        horizontalAlignment: Qt.AlignHCenter
        verticalAlignment: Qt.AlignVCenter
        readOnly: !control.editable
        validator: control.validator
        inputMethodHints: Qt.ImhFormattedNumbersOnly
        selectByMouse: true
    }
    up.indicator: Text {
        x: control.width - width - 8
        height: control.height
        text: "+"
        color: theme.c.textMuted
        font.pointSize: theme.fonts.uiSize + 2
        verticalAlignment: Text.AlignVCenter
    }
    down.indicator: Text {
        x: 8
        height: control.height
        text: "−"
        color: theme.c.textMuted
        font.pointSize: theme.fonts.uiSize + 2
        verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle {
        implicitWidth: 120
        implicitHeight: 32
        radius: theme.radius.md
        color: theme.c.surfaceAlt
        border.color: control.activeFocus ? theme.c.accent : theme.c.border
    }
}
