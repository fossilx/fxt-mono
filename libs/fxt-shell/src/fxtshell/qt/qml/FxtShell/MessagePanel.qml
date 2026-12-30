import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// The console above the status bar: everything the app told the user, the newest at the bottom.
Rectangle {
    id: panel
    property real most: 600                  // how high it can be dragged
    implicitHeight: Math.min(messages.height, most)
    color: theme.c.surface

    Rectangle { width: parent.width; height: 1; color: theme.c.border }

    ColumnLayout {
        anchors { fill: parent; topMargin: 1 }
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 12
            Layout.rightMargin: 6
            spacing: 2
            AppLabel { text: "Messages"; font.weight: Font.DemiBold; Layout.fillWidth: true }
            IconButton { objectName: "copyMessages"; iconName: "copy"; iconSize: 14; tip: "Copy all"; enabled: messages.count > 0; onClicked: messages.copy() }
            IconButton { objectName: "clearMessages"; iconName: "trash"; iconSize: 14; tip: "Clear"; enabled: messages.count > 0; onClicked: messages.clear() }
            IconButton { objectName: "closeMessages"; iconName: "close"; iconSize: 14; tip: "Close"; onClicked: messages.open = false }
        }
        ListView {
            id: list
            objectName: "messageList"
            property bool following: true    // stays at the end, unless scrolled up
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            leftMargin: 12
            model: messages
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            onMovementEnded: following = atYEnd
            onContentHeightChanged: if (following) positionViewAtEnd()
            onHeightChanged: if (following) positionViewAtEnd()
            Component.onCompleted: positionViewAtEnd()
            delegate: RowLayout {
                id: row
                required property string time
                required property string level
                required property string text
                width: list.width - 24
                spacing: 10
                AppLabel { text: row.time; level: "faint"; font.family: theme.fonts.mono; Layout.alignment: Qt.AlignTop; Layout.topMargin: 2 }
                TextEdit {                    // so that it can be selected
                    Layout.fillWidth: true
                    Layout.topMargin: 2
                    Layout.bottomMargin: 2
                    text: row.text
                    textFormat: TextEdit.PlainText
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    font { family: theme.fonts.ui; pointSize: theme.fonts.uiSize }
                    color: row.level === "error" ? theme.c.negative : row.level === "warning" ? theme.c.warning : theme.c.text
                    selectionColor: theme.c.accent
                    selectedTextColor: theme.c.accentText
                }
            }
        }
    }

    AppLabel { anchors.centerIn: parent; visible: messages.count === 0; text: "No messages yet"; level: "faint" }

    MouseArea {                              // drag the edge to make it higher
        property real from: 0
        anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: -3 }
        height: 7
        cursorShape: Qt.SizeVerCursor
        preventStealing: true
        onPressed: mouse => from = mapToItem(null, 0, mouse.y).y + panel.height
        onPositionChanged: mouse => messages.height = Math.min(panel.most, from - mapToItem(null, 0, mouse.y).y)
    }
}
