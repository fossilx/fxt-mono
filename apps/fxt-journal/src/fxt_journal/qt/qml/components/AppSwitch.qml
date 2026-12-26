import QtQuick
import QtQuick.Controls.Basic

Switch {
    id: control
    font.family: theme.fonts.ui
    font.pointSize: theme.fonts.uiSize
    spacing: 10
    indicator: Rectangle {
        implicitWidth: 36
        implicitHeight: 20
        x: control.leftPadding
        y: (control.height - height) / 2
        radius: 10
        color: control.checked ? theme.c.accent : theme.c.surfaceHover
        border.color: control.checked ? theme.c.accent : theme.c.borderStrong
        Rectangle {
            x: control.checked ? parent.width - width - 3 : 3
            y: 3
            width: 14
            height: 14
            radius: 7
            color: control.checked ? theme.c.accentText : theme.c.textMuted
            Behavior on x { NumberAnimation { duration: 120 } }
        }
    }
    contentItem: Text {
        leftPadding: control.indicator.width + control.spacing
        text: control.text
        font: control.font
        color: theme.c.text
        verticalAlignment: Text.AlignVCenter
    }
}
