import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

// One generated setting row (spec 60): marker, title, description, control, reset.
// `section` is a section dict from prefs.sections; `field` one of its fields; `scope` "user" | "session".
Item {
    id: row
    required property var section
    required property var field
    required property string scope
    signal restartNeeded()

    readonly property string key: field.key
    readonly property bool sessionScope: scope === "session"
    readonly property var userLayer: section.user || ({})
    readonly property var sessionLayer: section.session || ({})
    readonly property bool modified: sessionScope ? (key in sessionLayer) : (key in userLayer)
    // the value this scope shows: its own if set, else what it inherits
    readonly property var value: sessionScope
        ? (key in sessionLayer ? sessionLayer[key] : key in userLayer ? userLayer[key] : field.default)
        : (key in userLayer ? userLayer[key] : field.default)
    readonly property bool disabled: field.disabled_if !== "" && !!(section.effective || {})[field.disabled_if]
    readonly property string note: {
        if (!sessionScope && (section.sources || {})[key] === "session")
            return "Overridden in this session"
        if (sessionScope && !modified)
            return key in userLayer ? "Using your user setting" : "Using the default"
        return ""
    }
    property string error: ""

    implicitHeight: col.implicitHeight + 16
    Layout.fillWidth: true

    function commit(v) {
        if (typeof v === "number" && !isFinite(v)) { error = "Not a number"; return }
        if (v === undefined) v = null           // Python None arrives in QML as undefined
        error = prefs.set(section.id, key, v, scope)
        if (!error && field.restart) restartNeeded()
    }

    HoverHandler { id: hover }
    Rectangle {
        anchors.fill: parent
        radius: theme.radius.md
        color: hover.hovered ? theme.c.surfaceHover : "transparent"
        opacity: 0.6
    }
    // modified marker (VS Code's blue bar)
    Rectangle {
        visible: row.modified
        width: 2
        x: 0; y: 8
        height: parent.height - 16
        radius: 1
        color: theme.c.accent
    }

    ColumnLayout {
        id: col
        x: 12; y: 8
        width: parent.width - 24
        spacing: 4
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            AppLabel {
                text: (row.field.group ? row.field.group + ": " : "") + row.field.title
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
            AppLabel { visible: row.note !== ""; text: row.note; level: "caption"; color: theme.c.textFaint }
            IconButton {
                visible: row.modified
                iconName: "reset"
                iconSize: 13
                implicitWidth: 22; implicitHeight: 22
                tip: row.sessionScope ? "Remove the session override" : "Reset to the default"
                onClicked: { row.error = ""; prefs.reset(row.section.id, row.key, row.scope)
                             if (row.field.restart) row.restartNeeded() }
            }
        }
        AppLabel {
            visible: text !== ""
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "muted"
            text: row.field.description + (row.field.restart ? (row.field.description ? " " : "") + "Takes effect after a restart." : "")
        }
        Loader {
            Layout.fillWidth: true
            enabled: !row.disabled
            opacity: enabled ? 1 : 0.5
            sourceComponent: row.field.kind === "bool" ? boolC
                           : row.field.kind === "choice" ? choiceC
                           : row.field.kind === "text" ? textC : numberC
        }
        AppLabel { visible: row.error !== ""; text: row.error; color: theme.c.negative; level: "caption" }
    }

    Component {
        id: boolC
        RowLayout {
            AppSwitch {
                id: bsw
                checked: !!row.value
                text: checked ? "On" : "Off"
                // user clicks break the binding; restore it so resets and failed saves show the real value
                onToggled: { row.commit(checked); checked = Qt.binding(() => !!row.value) }
            }
        }
    }

    Component {
        id: choiceC
        RowLayout {
            readonly property var items: (row.field.nullable ? [{ value: null, label: row.field.null_label }] : [])
                .concat(row.field.choices_from ? prefs.choices(row.field.choices_from) : row.field.choices)
            AppComboBox {
                Layout.preferredWidth: 320
                model: parent.items
                textRole: "label"
                function indexOf() {
                    return Math.max(0, parent.items.findIndex(c => (c.value == null && row.value == null) || c.value === row.value))
                }
                currentIndex: indexOf()
                onActivated: { row.commit(parent.items[currentIndex].value); currentIndex = Qt.binding(indexOf) }
            }
        }
    }

    Component {
        id: textC
        RowLayout {
            AppTextField {
                Layout.preferredWidth: 320
                text: row.value == null ? "" : String(row.value)
                onEditingFinished: {
                    if (text !== String(row.value)) row.commit(text)
                    text = Qt.binding(() => row.value == null ? "" : String(row.value))
                }
            }
        }
    }

    // int / float, optionally with an "Auto" (null) switch
    Component {
        id: numberC
        RowLayout {
            id: nrow
            spacing: 8
            readonly property bool isNull: row.value == null
            readonly property real step: row.field.step || (row.field.kind === "int" ? 1 : 0.1)
            readonly property int decimals: row.field.kind === "int" ? 0 : (row.field.decimals != null ? row.field.decimals : 2)
            function clamp(v) {
                const min = row.field.minimum, max = row.field.maximum
                if (min != null && v <= min) v = (min > 0 || row.field.kind === "int") ? min : step
                if (max != null) v = Math.min(v, max)
                return Number(v.toFixed(decimals))
            }
            function bump(dir) {
                const base = isNull ? (row.field.minimum != null ? Math.max(1, row.field.minimum) : 1) : Number(row.value)
                row.commit(clamp(base + dir * step))
            }
            AppSwitch {
                visible: row.field.nullable
                text: row.field.null_label
                checked: nrow.isNull
                onToggled: {
                    row.commit(checked ? null : nrow.clamp(row.field.default != null ? row.field.default
                                                           : Math.max(1, row.field.minimum || 1)))
                    checked = Qt.binding(() => nrow.isNull)
                }
            }
            Rectangle {
                visible: !nrow.isNull
                implicitWidth: 150
                implicitHeight: 32
                radius: theme.radius.md
                color: theme.c.surfaceAlt
                border.color: input.activeFocus ? theme.c.accent : theme.c.border
                IconButton {
                    id: minus
                    anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: 3 }
                    iconName: "minus"; iconSize: 12; implicitWidth: 24; implicitHeight: 24
                    onClicked: nrow.bump(-1)
                }
                TextInput {
                    id: input
                    anchors { left: minus.right; right: plus.left; verticalCenter: parent.verticalCenter }
                    horizontalAlignment: Text.AlignHCenter
                    font.family: theme.fonts.mono
                    font.pointSize: theme.fonts.uiSize
                    color: theme.c.text
                    selectByMouse: true
                    text: nrow.isNull ? "" : Number(row.value).toFixed(nrow.decimals)
                    validator: RegularExpressionValidator { regularExpression: /^-?\d*[.,]?\d*$/ }
                    onEditingFinished: {
                        const v = parseFloat(text.replace(",", "."))
                        if (!isNaN(v) && v !== Number(row.value)) row.commit(row.field.kind === "int" ? Math.round(v) : v)
                        text = Qt.binding(() => nrow.isNull ? "" : Number(row.value).toFixed(nrow.decimals))
                    }
                    Keys.onUpPressed: nrow.bump(1)
                    Keys.onDownPressed: nrow.bump(-1)
                    WheelHandler {
                        acceptedModifiers: Qt.ControlModifier
                        onWheel: ev => nrow.bump(ev.angleDelta.y > 0 ? 1 : -1)
                    }
                }
                IconButton {
                    id: plus
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter; rightMargin: 3 }
                    iconName: "plus"; iconSize: 12; implicitWidth: 24; implicitHeight: 24
                    onClicked: nrow.bump(1)
                }
            }
            AppLabel { visible: !nrow.isNull && row.field.unit !== ""; text: row.field.unit; level: "muted" }
            Item { Layout.fillWidth: true }
        }
    }
}
