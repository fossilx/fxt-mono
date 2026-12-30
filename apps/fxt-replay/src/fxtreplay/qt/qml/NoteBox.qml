import QtQuick
import QtQuick.Layouts
import FxtShell

// Offers a note about the change just made. It never takes the focus, and leaves by itself when ignored.
Rectangle {
    id: box
    required property var session
    property int seq: 0
    function finish() {
        const about = seq
        seq = 0                                              // first, since the answer closes the box
        if (about) session.answerNote(about, field.text)
    }
    function follow() {
        const asked = session.noteBox
        if ((asked.seq || 0) === seq) return
        if (asked.seq && seq && field.text) session.answerNote(seq, field.text)     // it was about the change before
        seq = asked.seq || 0
        field.text = ""
        if (seq) {
            what.text = asked.text
            patience.restart()
        }
    }

    objectName: "noteBox"
    visible: seq !== 0
    width: Math.min(440, parent.width - 24)
    height: row.implicitHeight + 12
    radius: theme.radius.md
    color: theme.c.surface
    border.color: theme.c.borderStrong

    Connections { target: box.session; function onNoteAsked() { box.follow() } }
    Timer { id: patience; interval: 12000; onTriggered: if (!field.activeFocus) box.finish() }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; hoverEnabled: true }      // not for the chart below

    RowLayout {
        id: row
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 12; rightMargin: 6 }
        spacing: 8
        AppLabel { id: what; level: "muted"; elide: Text.ElideRight; Layout.maximumWidth: box.width * 0.5 }
        AppTextField {
            id: field
            objectName: "changeNote"
            Layout.fillWidth: true
            implicitWidth: 80
            placeholderText: "Why? (optional)"
            onActiveFocusChanged: if (!activeFocus) patience.restart()
            onAccepted: box.finish()
        }
        IconButton { objectName: "skipNote"; iconName: "close"; iconSize: 12; tip: "Close"; onClicked: { field.text = ""; box.finish() } }
    }
}
