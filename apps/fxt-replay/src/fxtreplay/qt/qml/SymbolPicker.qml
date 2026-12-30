import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// Symbols from any source, chosen one by one.
ColumnLayout {
    id: picker
    property var picked: []                  // {id, symbol, sourceName, origin, description, resolution, years}
    property string trading: ""              // the id of the trading source
    property bool downloads: false           // it only has the symbols chosen for the session
    // A trading source that doesn't download has all its symbols in the session already.
    readonly property string skip: downloads ? "" : trading
    readonly property bool possible: home.sources.some(s => s.id !== skip)
    property var found: []
    property string note: ""
    signal changed()

    function reset() {
        search.text = ""
        look()
    }
    function look() {
        const answer = home.search(search.text, skip)
        found = answer.symbols
        note = !search.text.trim() || found.length ? "" : ["Nothing found."].concat(answer.problems).join(" ")
    }
    function add(item) {
        if (!picked.some(p => p.id === item.id)) { picked = picked.concat([item]); changed() }
        reset()
    }
    function remove(id) { picked = picked.filter(p => p.id !== id); changed() }

    Layout.fillWidth: true
    spacing: 8

    Flow {
        visible: picker.picked.length > 0
        Layout.fillWidth: true
        spacing: 6
        Repeater {
            model: picker.picked
            Rectangle {
                id: chip
                required property var modelData
                width: label.implicitWidth + 44
                height: 28
                radius: 14
                color: theme.c.surfaceAlt
                border.color: theme.c.border
                NotedLabel {
                    id: label
                    x: 12
                    anchors.verticalCenter: parent.verticalCenter
                    prefix: chip.modelData.symbol + "  ·  "
                    parts: [{ text: chip.modelData.sourceName, note: chip.modelData.origin }]
                }
                IconButton {
                    anchors { right: parent.right; rightMargin: 2; verticalCenter: parent.verticalCenter }
                    width: 24; height: 24
                    iconName: "close"
                    iconSize: 11
                    tip: "Remove"
                    onClicked: picker.remove(chip.modelData.id)
                }
            }
        }
    }
    AppTextField {
        id: search
        objectName: "symbolSearch"
        visible: picker.possible
        Layout.fillWidth: true
        placeholderText: "Find a symbol to add, like EURUSD or index"
        onTextEdited: picker.look()
        onAccepted: if (picker.found.length) picker.add(picker.found[0])
    }
    AppLabel {
        visible: text !== ""
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "muted"
        text: picker.possible ? picker.note : "Add another source on the home screen to choose from it here."
    }
    Rectangle {
        visible: picker.found.length > 0
        Layout.fillWidth: true
        implicitHeight: Math.min(6, picker.found.length) * 30 + 8
        radius: theme.radius.md
        color: theme.c.surfaceAlt
        border.color: theme.c.border
        ListView {
            anchors { fill: parent; margins: 4 }
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: picker.found
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: hit
                required property var modelData
                required property int index
                objectName: "found" + index
                width: ListView.view.width
                height: 30
                radius: theme.radius.sm
                color: over.hovered ? theme.c.surfaceHover : "transparent"
                HoverHandler { id: over }
                TapHandler { onTapped: picker.add(hit.modelData) }
                RowLayout {
                    anchors { fill: parent; leftMargin: 8; rightMargin: 16 }
                    spacing: 12
                    AppLabel { text: hit.modelData.symbol; Layout.preferredWidth: 150 }
                    AppLabel { text: hit.modelData.description; level: "muted"; Layout.fillWidth: true }
                    NotedLabel { parts: [{ text: hit.modelData.sourceName, note: hit.modelData.origin }]; level: "caption" }
                }
            }
        }
    }
}
