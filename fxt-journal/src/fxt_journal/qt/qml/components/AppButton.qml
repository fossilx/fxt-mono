import QtQuick
import QtQuick.Controls.Basic

Button {
    id: control
    property bool primary: false
    property bool subtle: false
    property color textColor: primary ? theme.c.accentText : theme.c.text

    font.family: theme.fonts.ui
    font.pointSize: theme.fonts.uiSize
    font.weight: Font.Medium
    topPadding: 7
    bottomPadding: 7
    leftPadding: 14
    rightPadding: 14
    hoverEnabled: true

    contentItem: Text {
        text: control.text
        font: control.font
        color: control.textColor
        opacity: control.enabled ? 1.0 : 0.45
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    background: Rectangle {
        implicitHeight: 32
        radius: theme.radius.md
        color: control.primary
            ? (control.down ? theme.c.accent : control.hovered ? theme.c.accentHover : theme.c.accent)
            : (control.down ? theme.c.surfaceHover
               : control.hovered ? theme.c.surfaceHover
               : control.subtle ? "transparent" : theme.c.surfaceAlt)
        border.width: control.primary || control.subtle ? 0 : 1
        border.color: theme.c.border
        opacity: control.enabled ? 1.0 : 0.6
        Behavior on color { ColorAnimation { duration: 90 } }
    }
}
