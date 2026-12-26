import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: control
    font.family: theme.fonts.ui
    font.pointSize: theme.fonts.uiSize
    leftPadding: 10
    hoverEnabled: true

    contentItem: Text {
        leftPadding: 10
        rightPadding: control.indicator.width + 6
        text: control.displayText
        font: control.font
        color: theme.c.text
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Icon {
        x: control.width - width - 10
        y: (control.height - height) / 2
        name: "chevron-down"
        size: 14
        color: theme.c.textMuted
    }
    background: Rectangle {
        implicitWidth: 180
        implicitHeight: 32
        radius: theme.radius.md
        color: control.hovered ? theme.c.surfaceHover : theme.c.surfaceAlt
        border.width: 1
        border.color: control.activeFocus ? theme.c.accent : theme.c.border
    }
    delegate: ItemDelegate {
        id: d
        required property var modelData
        required property int index
        width: ListView.view ? ListView.view.width : control.width
        hoverEnabled: true
        contentItem: Text {
            text: control.textRole && typeof d.modelData === "object" ? d.modelData[control.textRole] : d.modelData
            font: control.font
            color: control.currentIndex === d.index ? theme.c.accent : theme.c.text
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle { color: d.hovered ? theme.c.surfaceHover : "transparent" }
    }
    popup: Popup {
        y: control.height + 4
        width: control.width
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 320)
        padding: 4
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }
        background: Rectangle {
            radius: theme.radius.md
            color: theme.c.surface
            border.color: theme.c.borderStrong
        }
    }
}
