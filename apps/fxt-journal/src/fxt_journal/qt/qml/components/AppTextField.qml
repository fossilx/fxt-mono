import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: control
    property bool mono: false
    font.family: mono ? theme.fonts.mono : theme.fonts.ui
    font.pointSize: mono ? theme.fonts.monoSize : theme.fonts.uiSize
    color: theme.c.text
    placeholderTextColor: theme.c.textFaint
    selectionColor: theme.c.accent
    selectedTextColor: theme.c.accentText
    leftPadding: 10
    rightPadding: 10
    topPadding: 7
    bottomPadding: 7
    background: Rectangle {
        implicitWidth: 200
        implicitHeight: 32
        radius: theme.radius.md
        color: theme.c.surfaceAlt
        border.width: 1
        border.color: control.activeFocus ? theme.c.accent : theme.c.border
    }
}
