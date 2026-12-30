import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// Symbols chosen one by one, from any source or `among` some.
ColumnLayout {
    id: picker
    property var picked: []                  // {id, symbol, sourceName, origin, description, resolution, years}
    property string trading: ""              // the id of the trading source
    property bool downloads: false           // it only has the symbols chosen for the session
    // A trading source that doesn't download has all its symbols in the session already.
    readonly property string skip: downloads ? "" : trading
    readonly property bool possible: among !== null || home.sources.some(s => s.id !== skip)
    property var among: null                 // a list like `picked`; their source needs no mention then
    property bool browsing: false            // shows all of `among`
    property string placeholder: "Find a symbol to add, like EURUSD or index"
    property var found: []
    property string note: ""
    signal changed()

    function reset() {
        search.text = ""
        browsing = false
        look()
    }
    function look() {
        const left = among ? among.filter(s => !picked.some(p => p.id === s.id)) : []
        if (search.text.trim()) browsing = false
        const answer = !among ? home.search(search.text, skip)
                              : { symbols: browsing ? left : home.matching(search.text, left), problems: [] }
        found = answer.symbols
        note = !search.text.trim() || found.length ? "" : ["Nothing found."].concat(answer.problems).join(" ")
    }
    function add(item) {
        if (!picked.some(p => p.id === item.id)) { picked = picked.concat([item]); changed() }
        if (browsing) look()
        else reset()
    }
    function remove(id) { picked = picked.filter(p => p.id !== id); changed(); if (browsing) look() }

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
                    prefix: chip.modelData.symbol + (picker.among ? "" : "  ·  ")
                    parts: picker.among ? [] : [{ text: chip.modelData.sourceName, note: chip.modelData.origin }]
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
    RowLayout {
        visible: picker.possible
        Layout.fillWidth: true
        spacing: 6
        AppTextField {
            id: search
            objectName: "symbolSearch"
            Layout.fillWidth: true
            placeholderText: picker.placeholder
            onTextEdited: picker.look()
            onAccepted: if (picker.found.length) picker.add(picker.found[0])
        }
        IconButton {
            objectName: "browseSymbols"
            visible: picker.among !== null
            iconName: picker.browsing ? "chevron-up" : "chevron-down"
            tip: picker.browsing ? "Close the list" : "Show all"
            onClicked: { search.text = ""; picker.browsing = !picker.browsing; picker.look() }
        }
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
                    NotedLabel { visible: !picker.among; parts: [{ text: hit.modelData.sourceName, note: hit.modelData.origin }]; level: "caption" }
                }
            }
        }
    }
}
