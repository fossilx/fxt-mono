import QtQuick
import QtQuick.Layouts
import FxtShell

// Adds or edits a source. The fields come from the source type's settings model.
Modal {
    id: dialog
    property string sourceId: ""             // empty: a new one
    property var type: home.sourceTypes[0]
    property var values: ({})
    property var result: null                // of the test
    property string problem: ""

    function start(source) {
        sourceId = source ? source.id : ""
        type = home.sourceTypes.find(t => source && t.id === source.type) || home.sourceTypes[0]
        values = Object.assign({}, type.defaults, source ? source.params : {})
        nameField.text = source ? source.name : ""
        result = null
        problem = ""
        open()
    }
    function set(key, value) {
        values = Object.assign({}, values, { [key]: value })
        result = null
    }

    title: sourceId ? "Edit source" : "Add source"

    Field { label: "Name"; AppTextField { id: nameField; objectName: "sourceName"; Layout.fillWidth: true } }
    Field {
        label: "Type"
        hint: dialog.type.description
        AppComboBox {
            Layout.fillWidth: true
            enabled: dialog.sourceId === ""
            model: home.sourceTypes
            textRole: "name"
            noteRole: "origin"
            currentIndex: home.sourceTypes.findIndex(t => t.id === dialog.type.id)
            onActivated: index => {
                dialog.type = home.sourceTypes[index]
                dialog.values = Object.assign({}, dialog.type.defaults)
                dialog.result = null
            }
        }
    }
    Repeater {
        model: dialog.type.fields
        Field {
            id: item
            required property var modelData
            readonly property var value: dialog.values[modelData.key]
            label: modelData.title + (modelData.unit ? " (" + modelData.unit + ")" : "")
            hint: modelData.description
            AppSwitch {
                visible: item.modelData.kind === "bool"
                checked: !!item.value
                text: checked ? "On" : "Off"
                onToggled: dialog.set(item.modelData.key, checked)
            }
            AppComboBox {
                visible: item.modelData.kind === "choice"
                Layout.fillWidth: true
                model: item.modelData.choices
                textRole: "label"
                currentIndex: item.modelData.choices.findIndex(c => c.value === item.value)
                onActivated: index => dialog.set(item.modelData.key, item.modelData.choices[index].value)
            }
            AppTextField {
                visible: ["text", "int", "float"].includes(item.modelData.kind)
                Layout.fillWidth: true
                text: item.value === undefined || item.value === null ? "" : String(item.value)
                onTextEdited: dialog.set(item.modelData.key, text)
            }
        }
    }
    AppLabel {
        visible: text !== ""
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: dialog.problem || (dialog.result ? dialog.result.text : "")
        color: dialog.problem || (dialog.result && !dialog.result.ok) ? theme.c.negative : theme.c.positive
    }

    footer: [
        AppButton { objectName: "testSource"; text: "Test"; onClicked: { dialog.problem = ""; dialog.result = home.testSource(dialog.type.id, JSON.stringify(dialog.values)) } },
        Item { Layout.fillWidth: true },
        AppButton { text: "Cancel"; subtle: true; onClicked: dialog.close() },
        AppButton {
            objectName: "saveSource"
            text: "Save"
            primary: true
            onClicked: {
                dialog.problem = home.saveSource(dialog.sourceId, nameField.text, dialog.type.id, JSON.stringify(dialog.values))
                if (!dialog.problem) dialog.close()
            }
        }
    ]
}
