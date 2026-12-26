import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "components"

Modal {
    id: dlg
    title: "New session"
    width: Math.min(600, parent ? parent.width - 80 : 600)

    property var strategies: []
    property var current: strategies.length && strategyBox.currentIndex >= 0 ? strategies[strategyBox.currentIndex] : null
    property var values: ({})
    property var issues: []
    property string error: ""
    // data source (spec 31): preselected default; coverage warnings for the chosen one
    readonly property var sourceItems: sources.list.filter(s => s.available)
    property string sourceSlug: ""
    property var coverage: []
    property int valuesVersion: 0
    onValuesVersionChanged: coverageTimer.restart()
    onSourceSlugChanged: coverageTimer.restart()
    onCurrentChanged: coverageTimer.restart()
    Timer {
        id: coverageTimer
        interval: 350
        onTriggered: {
            if (!dlg.visible || !dlg.current || !dlg.sourceSlug) { dlg.coverage = []; return }
            const r = JSON.parse(sources.coverage(dlg.sourceSlug, dlg.current.id, JSON.stringify(dlg.values)))
            dlg.coverage = r.ok ? r.data : []
        }
    }
    // the session's address name (spec 07): follows the name until edited by hand
    property bool slugEdited: false
    readonly property string autoSlug: session.suggestSlug(nameField.text || nameField.placeholderText || "session")
    readonly property string slugValue: slugEdited ? slugField.text : autoSlug
    readonly property string slugProblem: slugValue ? session.slugProblem(slugValue, "") : "The address name can't be empty"

    onAboutToShow: {
        const r = JSON.parse(session.strategies())
        strategies = r.ok ? r.data : []
        resetValues()
        nameField.text = ""
        slugEdited = false
        slugField.text = Qt.binding(() => dlg.autoSlug)
        seedField.text = ""
        orderBox.currentIndex = 0
        error = ""
        issues = []
        sourceSlug = sources.defaultSlug
        coverage = []
        coverageTimer.restart()
    }

    function resetValues() {
        values = current ? Object.assign({}, current.params_defaults) : {}
        valuesVersion++
    }
    function fieldList() {
        if (!current) return []
        const props = current.params_schema.properties
        // Optional fields come through as anyOf [{type: X}, {type: "null"}]: flatten to type X + optional.
        return Object.keys(props).map(k => {
            const f = Object.assign({ key: k }, props[k])
            if (f.anyOf) {
                const real = f.anyOf.find(o => o.type !== "null") || {}
                Object.assign(f, real)
                f.optional = f.anyOf.some(o => o.type === "null")
            }
            return f
        })
    }
    function setValue(k, v) { values[k] = v; valuesVersion++ }

    function create() {
        if (slugProblem) { error = slugProblem; issues = []; return }
        const r = JSON.parse(session.createSession(nameField.text, current.id, JSON.stringify(values),
                                                   orderBox.currentIndex === 0 ? "in_order" : "shuffled",
                                                   seedField.text, slugValue, sourceSlug))
        if (r.ok) {
            dlg.close()
        } else {
            error = r.error
            issues = r.issues
        }
    }

    AppLabel { text: "Name"; level: "muted" }
    AppTextField {
        id: nameField
        Layout.fillWidth: true
        placeholderText: current ? current.name + " · " + (values.symbol || "") : ""
    }

    AppLabel { text: "Address name"; level: "muted" }
    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        AppLabel { text: "fxt://"; level: "faint"; font.family: theme.fonts.mono }
        AppTextField {
            id: slugField
            Layout.fillWidth: true
            mono: true
            text: dlg.autoSlug                 // until edited by hand (typing breaks this binding)
            onTextEdited: dlg.slugEdited = true
            validator: RegularExpressionValidator { regularExpression: /[a-z0-9-]{0,48}/ }
        }
    }
    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "caption"
        color: dlg.slugProblem ? theme.c.negative : theme.c.textFaint
        text: dlg.slugProblem || "Used in addresses and links: fxt://" + dlg.slugValue + "/<period>/<page>. Also the file name."
    }

    AppLabel { text: "Strategy"; level: "muted" }
    AppComboBox {
        id: strategyBox
        Layout.fillWidth: true
        model: dlg.strategies
        textRole: "name"
        onCurrentIndexChanged: dlg.resetValues()
    }
    AppLabel {
        visible: !!(dlg.current && dlg.current.description)
        text: dlg.current ? dlg.current.description : ""
        level: "caption"
        wrapMode: Text.Wrap
        Layout.fillWidth: true
    }

    AppLabel { text: "Data"; level: "muted" }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        AppComboBox {
            id: sourceBox
            objectName: "sourceBox"
            Layout.fillWidth: true
            model: dlg.sourceItems
            textRole: "name"
            currentIndex: Math.max(0, dlg.sourceItems.findIndex(s => s.slug === dlg.sourceSlug))
            onActivated: dlg.sourceSlug = dlg.sourceItems[currentIndex].slug
        }
        AppButton { text: "Manage…"; subtle: true; onClicked: win.openSettings("data-sources") }
    }
    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "caption"
        color: dlg.coverage.length ? theme.c.warning : theme.c.textFaint
        text: dlg.coverage.length ? "Missing in this source (charts there will be empty):\n• " + dlg.coverage.join("\n• ")
                                  : (dlg.sourceItems.find(s => s.slug === dlg.sourceSlug) || {}).summary || ""
    }

    Rectangle { Layout.fillWidth: true; height: 1; color: theme.c.border; Layout.topMargin: 4 }
    AppLabel { text: "Strategy parameters"; font.weight: Font.Medium }

    // Form generated from the strategy's params JSON schema.
    GridLayout {
        Layout.fillWidth: true
        columns: 2
        columnSpacing: 14
        rowSpacing: 10
        Repeater {
            model: dlg.current ? dlg.fieldList() : []
            delegate: Item {
                id: fieldItem
                required property var modelData
                Layout.columnSpan: 2
                Layout.fillWidth: true
                implicitHeight: fieldRow.implicitHeight
                RowLayout {
                    id: fieldRow
                    width: parent.width
                    spacing: 14
                    AppLabel {
                        text: fieldItem.modelData.title || fieldItem.modelData.key
                        level: "muted"
                        Layout.preferredWidth: 150
                    }
                    Loader {
                        Layout.fillWidth: true
                        property var field: fieldItem.modelData
                        sourceComponent: field.type === "array" && field.items && field.items.enum ? chipsField
                                       : field.enum ? enumField
                                       : field.optional && field.type === "integer" ? optionalIntField
                                       : field.type === "integer" || field.type === "number" ? numberField
                                       : textField
                    }
                }
            }
        }
    }

    Component {
        id: textField
        AppTextField {
            property var field: parent ? parent.field : null
            text: field ? String(dlg.values[field.key] ?? "") : ""
            placeholderText: field && field.format === "date" ? "YYYY-MM-DD" : ""
            mono: field && field.format === "date"
            onTextEdited: dlg.setValue(field.key, text)
        }
    }
    Component {
        id: optionalIntField
        ColumnLayout {
            property var field: parent ? parent.field : null
            spacing: 4
            AppTextField {
                Layout.fillWidth: true
                mono: true
                placeholderText: "blank = random"
                text: field && dlg.values[field.key] !== null && dlg.values[field.key] !== undefined ? String(dlg.values[field.key]) : ""
                validator: IntValidator { bottom: field && field.minimum !== undefined ? field.minimum : 0 }
                onTextEdited: dlg.setValue(field.key, text.trim() === "" ? null : parseInt(text))
            }
            AppLabel {
                visible: !!(field && field.description)
                Layout.fillWidth: true
                text: field ? (field.description || "") : ""
                level: "caption"
                wrapMode: Text.Wrap
            }
        }
    }
    Component {
        id: numberField
        AppSpinBox {
            property var field: parent ? parent.field : null
            from: field && field.minimum !== undefined ? field.minimum : -1000000
            to: field && field.maximum !== undefined ? field.maximum : 1000000
            value: field ? (dlg.values[field.key] ?? 0) : 0
            onValueModified: dlg.setValue(field.key, value)
        }
    }
    // list of choices (spec 21): toggle chips, at least `minItems` on
    Component {
        id: chipsField
        Flow {
            property var field: parent ? parent.field : null
            readonly property var chosen: field ? (dlg.valuesVersion, dlg.values[field.key] || []) : []
            spacing: 6
            Repeater {
                model: parent.field ? parent.field.items.enum : []
                delegate: AbstractButton {
                    id: chip
                    required property var modelData
                    readonly property bool on: parent.chosen.indexOf(modelData) >= 0
                    objectName: "chip-" + modelData
                    hoverEnabled: true
                    implicitWidth: chipText.implicitWidth + 22
                    implicitHeight: 28
                    onClicked: {
                        const f = parent.field
                        const cur = (dlg.values[f.key] || []).slice()
                        const i = cur.indexOf(modelData)
                        if (i >= 0) {
                            if (cur.length <= (f.minItems || 0)) return
                            cur.splice(i, 1)
                        } else {
                            cur.push(modelData)
                            cur.sort((a, b) => f.items.enum.indexOf(a) - f.items.enum.indexOf(b))
                        }
                        dlg.setValue(f.key, cur)
                    }
                    background: Rectangle {
                        radius: 14
                        color: chip.on ? theme.c.accentSoft : chip.hovered ? theme.c.surfaceHover : "transparent"
                        border.color: chip.on ? theme.c.accent : theme.c.border
                    }
                    contentItem: AppLabel {
                        id: chipText
                        text: chip.modelData
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        color: chip.on ? theme.c.accent : theme.c.textMuted
                        font.weight: chip.on ? Font.DemiBold : Font.Normal
                    }
                }
            }
        }
    }
    Component {
        id: enumField
        AppComboBox {
            property var field: parent ? parent.field : null
            model: field ? field.enum : []
            currentIndex: field ? Math.max(0, field.enum.indexOf(dlg.values[field.key])) : 0
            onActivated: dlg.setValue(field.key, field.enum[currentIndex])
        }
    }

    Rectangle { Layout.fillWidth: true; height: 1; color: theme.c.border; Layout.topMargin: 4 }
    AppLabel { text: "Session settings"; font.weight: Font.Medium }
    RowLayout {
        Layout.fillWidth: true
        spacing: 14
        AppLabel { text: "Order"; level: "muted"; Layout.preferredWidth: 150 }
        AppComboBox {
            id: orderBox
            Layout.fillWidth: true
            model: ["In order", "Shuffled"]
        }
    }
    AppLabel {
        visible: orderBox.currentIndex === 1
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "caption"
        color: theme.c.warning
        text: "Shuffling can't stop you from \"remembering\" history: a later period's lookback contains outcomes of earlier periods you haven't done yet. Best for short, self-contained questions."
    }
    RowLayout {
        visible: orderBox.currentIndex === 1
        Layout.fillWidth: true
        spacing: 14
        AppLabel { text: "Seed"; level: "muted"; Layout.preferredWidth: 150 }
        AppTextField { id: seedField; Layout.fillWidth: true; mono: true; placeholderText: "random"; validator: IntValidator { bottom: 1 } }
    }

    Rectangle {
        visible: dlg.error !== ""
        Layout.fillWidth: true
        implicitHeight: errCol.implicitHeight + 20
        radius: theme.radius.md
        color: Qt.alpha(theme.c.negative, 0.12)
        border.color: Qt.alpha(theme.c.negative, 0.5)
        ColumnLayout {
            id: errCol
            anchors.fill: parent
            anchors.margins: 10
            AppLabel { text: dlg.error; color: theme.c.negative; wrapMode: Text.Wrap; Layout.fillWidth: true }
            Repeater {
                model: dlg.issues
                AppLabel { required property var modelData; text: "• " + modelData; level: "caption"; wrapMode: Text.Wrap; Layout.fillWidth: true }
            }
        }
    }

    footer: [
        Item { Layout.fillWidth: true },
        AppButton { text: "Cancel"; subtle: true; onClicked: dlg.close() },
        AppButton { text: "Create session"; primary: true; enabled: dlg.current !== null; onClicked: dlg.create() }
    ]
}
