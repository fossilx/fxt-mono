import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

Rectangle {
    implicitHeight: 26
    color: theme.c.titleBar
    bottomLeftRadius: Math.max(0, win.frameRadius - 1)
    bottomRightRadius: Math.max(0, win.frameRadius - 1)
    readonly property var info: session.isOpen ? JSON.parse(session.infoJson) : null

    Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: theme.c.border }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        spacing: 16
        // the open session's data source (spec 31); click to change it
        AbstractButton {
            id: dataButton
            objectName: "dataSourceButton"
            visible: parent.parent.info !== null
            readonly property var info: parent.parent.info
            readonly property var problem: info ? info.source_problem : null
            hoverEnabled: true
            implicitWidth: dataRow.implicitWidth + 12
            implicitHeight: 22
            onClicked: win.sourcePicker.openFor(info.source_slug)
            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: problem ? problem.message : "This session's data source. Click to change it."
            background: Rectangle { radius: theme.radius.sm; color: dataButton.hovered ? theme.c.surfaceHover : "transparent" }
            contentItem: Row {
                id: dataRow
                spacing: 6
                leftPadding: 6
                Rectangle {
                    width: 7; height: 7; radius: 3.5
                    anchors.verticalCenter: parent.verticalCenter
                    color: !dataButton.problem ? theme.c.positive
                         : dataButton.problem.level === "error" ? theme.c.negative : theme.c.warning
                }
                AppLabel {
                    anchors.verticalCenter: parent.verticalCenter
                    text: dataButton.info ? dataButton.info.source_name : ""
                    level: "caption"
                }
            }
        }
        AppLabel {
            visible: parent.parent.info !== null
            text: parent.parent.info
                ? parent.parent.info.completed + " / " + parent.parent.info.total + " complete  ·  "
                  + (parent.parent.info.order_mode === "shuffled" ? "shuffled (seed " + parent.parent.info.seed + ")" : "in order")
                : ""
            level: "caption"
        }
        Item { Layout.fillWidth: true }
        Row {
            visible: session.isOpen && session.lastSaved !== ""
            spacing: 4
            Icon { name: "check"; size: 12; color: theme.c.positive; anchors.verticalCenter: parent.verticalCenter }
            AppLabel { text: "Saved " + session.lastSaved; level: "caption"; anchors.verticalCenter: parent.verticalCenter }
        }
        AppLabel {
            visible: parent.parent.info !== null && !!parent.parent.info.path
            text: parent.parent.info && parent.parent.info.path ? parent.parent.info.path.split(/[\\/]/).pop() : ""
            level: "caption"
            color: theme.c.textFaint
            font.family: theme.fonts.mono
            font.pointSize: theme.fonts.monoSize * 0.85
        }
        AppLabel { text: "v" + app.version; level: "caption"; color: theme.c.textFaint }
    }
}
