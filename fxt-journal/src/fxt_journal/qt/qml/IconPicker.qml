import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// Marker icon picker (spec 07): search by name across the loaded icon sets, recent icons first.
// pick(current, callback): callback(iconId) runs when an icon is chosen.
Modal {
    id: dlg
    objectName: "iconPicker"
    title: "Choose an icon"
    width: Math.min(640, parent ? parent.width - 80 : 640)

    property var callback: null
    property string current: ""
    property string query: ""
    property string setFilter: ""
    property int selected: 0
    readonly property var results: icons.search(query, setFilter, 240)
    readonly property var recentShown: query === "" ? icons.recent.filter(i => !setFilter || i.startsWith(setFilter + ":")) : []
    readonly property var shown: recentShown.concat(results.filter(i => recentShown.indexOf(i) < 0)).slice(0, 240)

    function pick(currentIcon, cb) {
        current = currentIcon || ""
        callback = cb
        query = ""
        selected = 0
        open()
    }
    function choose(id) {
        if (!id) return
        icons.pushRecent(id)
        const cb = callback
        callback = null
        close()
        if (cb) cb(id)
    }
    onOpened: searchField.forceActiveFocus()
    onQueryChanged: selected = 0

    Item {
        Layout.fillWidth: true
        implicitHeight: Math.min(460, (dlg.parent ? dlg.parent.height : 700) - 220)

        ColumnLayout {
            anchors.fill: parent
            spacing: 10
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppTextField {
                    id: searchField
                    Layout.fillWidth: true
                    leftPadding: 32
                    placeholderText: "Search icons (flag, arrow up, target…)"
                    text: dlg.query
                    onTextEdited: dlg.query = text
                    Icon { name: "search"; size: 14; x: 10; anchors.verticalCenter: parent.verticalCenter }
                    Keys.onReturnPressed: dlg.choose(dlg.shown[dlg.selected])
                    Keys.onEnterPressed: dlg.choose(dlg.shown[dlg.selected])
                    Keys.onRightPressed: ev => { if (cursorPosition === text.length) { dlg.selected = Math.min(dlg.shown.length - 1, dlg.selected + 1); ev.accepted = true } else ev.accepted = false }
                    Keys.onLeftPressed: ev => { if (cursorPosition === text.length && dlg.selected > 0) { dlg.selected -= 1; ev.accepted = true } else ev.accepted = false }
                    Keys.onDownPressed: dlg.selected = Math.min(dlg.shown.length - 1, dlg.selected + grid.columns)
                    Keys.onUpPressed: dlg.selected = Math.max(0, dlg.selected - grid.columns)
                }
                AppComboBox {
                    visible: icons.sets.length > 1
                    Layout.preferredWidth: 180
                    model: [{ prefix: "", name: "All sets" }].concat(icons.sets)
                    textRole: "name"
                    onActivated: dlg.setFilter = model[currentIndex].prefix
                }
            }
            AppLabel {
                text: dlg.query === "" && dlg.recentShown.length ? "Recent first · " + dlg.results.length + " icons"
                      : dlg.results.length + (dlg.results.length === 240 ? "+ matches (refine the search)" : " matches")
                level: "caption"
            }
            GridView {
                id: grid
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                cellWidth: 52
                cellHeight: 52
                readonly property int columns: Math.max(1, Math.floor(width / cellWidth))
                model: dlg.shown
                currentIndex: dlg.selected
                onCurrentIndexChanged: positionViewAtIndex(currentIndex, GridView.Contain)
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { width: 8 }
                delegate: AbstractButton {
                    id: cell
                    required property var modelData
                    required property int index
                    width: 48; height: 48
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    onClicked: dlg.choose(modelData)
                    background: Rectangle {
                        radius: theme.radius.md
                        color: cell.index === dlg.selected ? theme.c.accentSoft : cell.hovered ? theme.c.surfaceHover : "transparent"
                        border.color: cell.modelData === dlg.current ? theme.c.accent : "transparent"
                    }
                    contentItem: Item {
                        Image {
                            anchors.centerIn: parent
                            width: 22; height: 22
                            sourceSize: Qt.size(44, 44)
                            source: icons.dataUrl(cell.modelData, theme.c.text)
                            asynchronous: true
                        }
                    }
                    ToolTip.visible: hovered
                    ToolTip.delay: 400
                    ToolTip.text: modelData
                }
            }
            RowLayout {
                Layout.fillWidth: true
                AppLabel {
                    Layout.fillWidth: true
                    text: dlg.shown.length ? dlg.shown[dlg.selected] || "" : "No icons match"
                    level: "muted"
                    font.family: theme.fonts.mono
                }
                AppButton { text: "Add icon sets…"; subtle: true; onClicked: icons.openFolder() }
            }
        }
    }

    footer: [
        AppLabel {
            text: "Icon sets: Iconify JSON files or folders of SVGs in the icons folder"
            level: "faint"
        },
        Item { Layout.fillWidth: true },
        AppButton { text: "Cancel"; subtle: true; onClicked: dlg.close() },
        AppButton { text: "Choose"; primary: true; enabled: dlg.shown.length > 0; onClicked: dlg.choose(dlg.shown[dlg.selected]) }
    ]
}
