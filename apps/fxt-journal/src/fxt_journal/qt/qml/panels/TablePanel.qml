import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

// Table panel (spec 10): a strategy-computed table. Native QML, no web view.
Rectangle {
    id: panel
    property string periodId
    property string rowId
    property string side
    property var view
    property var flickable
    property bool viewOnly: false
    readonly property string focusPair: rowId + "/" + side
    readonly property string focusRole: "panel"
    function takeFocus() { panel.forceActiveFocus() }

    property var result: null
    property string error: ""
    function reload() {
        const r = JSON.parse(session.table(periodId, side, rowId))
        if (r.ok) { result = r.data; error = "" } else { result = null; error = r.error }
    }
    Component.onCompleted: reload()
    Connections {
        target: session
        function onDataChanged() { panel.reload() }       // the session's source changed (spec 31)
    }

    function fmt(value, format) {
        if (value === null || value === undefined) return ""
        const [kind, arg] = (format || "text").split(":")
        const d = arg !== undefined ? parseInt(arg) : 2
        if (kind === "number") return Number(value).toFixed(d)
        if (kind === "signed") return (value > 0 ? "+" : value < 0 ? "−" : "") + Math.abs(Number(value)).toFixed(d)
        if (kind === "percent") return (Number(value) * 100).toFixed(d) + " %"
        if (kind === "time") {
            const t = typeof value === "number" ? new Date(value * 1000) : new Date(value)
            return t.toISOString().slice(0, 16).replace("T", " ")
        }
        return String(value)
    }
    function colorFor(value, format) {
        if ((format || "").startsWith("signed") && typeof value === "number" && value !== 0)
            return value > 0 ? theme.c.positive : theme.c.negative
        return theme.c.text
    }
    function alignFor(col) {
        if (col.align) return col.align === "right" ? Text.AlignRight : col.align === "center" ? Text.AlignHCenter : Text.AlignLeft
        return (col.format || "text") === "text" ? Text.AlignLeft : Text.AlignRight
    }

    color: theme.c.surfaceAlt
    radius: theme.radius.md
    border.color: activeFocus ? theme.c.accent : theme.c.border
    activeFocusOnTab: !viewOnly
    clip: true

    AppLabel {
        visible: panel.error !== ""
        anchors.centerIn: parent
        width: parent.width - 24
        wrapMode: Text.Wrap
        horizontalAlignment: Text.AlignHCenter
        text: panel.error
        level: "muted"
    }

    Flickable {
        visible: panel.result !== null
        anchors.fill: parent
        anchors.margins: 10
        contentHeight: table.implicitHeight
        clip: true
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: table
            width: parent.width
            spacing: 0
            // header
            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: 4
                Repeater {
                    model: panel.result ? panel.result.columns : []
                    AppLabel {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        Layout.preferredWidth: index === 0 ? 180 : 100
                        text: modelData.label
                        level: "caption"
                        font.weight: Font.DemiBold
                        horizontalAlignment: panel.alignFor(modelData)
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: theme.c.border }
            Repeater {
                model: panel.result ? panel.result.rows : []
                Rectangle {
                    id: rowRect
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    implicitHeight: 26
                    color: index % 2 ? "transparent" : Qt.rgba(1, 1, 1, theme.mode === "light" ? 0 : 0.02)
                    RowLayout {
                        anchors.fill: parent
                        Repeater {
                            model: panel.result ? panel.result.columns : []
                            AppLabel {
                                required property var modelData
                                required property int index
                                readonly property var cell: rowRect.modelData[index]
                                readonly property bool boxed: cell !== null && typeof cell === "object"
                                readonly property var value: boxed ? cell.value : cell
                                readonly property string format: boxed && cell.format ? cell.format : modelData.format
                                Layout.fillWidth: true
                                Layout.preferredWidth: index === 0 ? 180 : 100
                                text: panel.fmt(value, format)
                                color: panel.colorFor(value, format)
                                horizontalAlignment: panel.alignFor(modelData)
                                font.family: (modelData.format || "text") === "text" ? theme.fonts.ui : theme.fonts.mono
                                font.pointSize: (modelData.format || "text") === "text" ? theme.fonts.uiSize : theme.fonts.monoSize
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
            AppLabel {
                visible: !!(panel.result && panel.result.caption)
                Layout.fillWidth: true
                Layout.topMargin: 8
                text: panel.result ? (panel.result.caption || "") : ""
                level: "faint"
                wrapMode: Text.Wrap
            }
        }
    }
}
