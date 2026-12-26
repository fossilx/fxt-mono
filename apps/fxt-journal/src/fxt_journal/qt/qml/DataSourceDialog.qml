import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import "components"

// Add or edit a data source instance (spec 31): name, address name, the type's generated fields.
// Secret fields are never shown back; leaving one empty while editing keeps the stored value.
Modal {
    id: dlg
    title: editing ? "Edit data source" : "Add " + (typeInfo ? typeInfo.name : "data source")
    width: Math.min(620, parent ? parent.width - 80 : 620)

    property string typeId: ""
    readonly property var typeInfo: sources.types.find(t => t.id === typeId) || null
    property string editSlug: ""                 // "" = adding
    readonly property bool editing: editSlug !== ""
    property var values: ({})
    property var secrets: ({})
    property var secretsSet: []
    property var testResult: null
    property bool testing: false
    property string error: ""
    property bool slugEdited: false
    signal saved(string slug)

    readonly property string autoSlug: editing ? editSlug : sources.suggestSlug(nameField.text || (typeInfo ? typeInfo.name : "source"))
    readonly property string slugValue: editing ? editSlug : (slugEdited ? slugField.text : autoSlug)
    readonly property string slugProblem: editing ? "" : (slugValue ? sources.slugProblem(slugValue) : "The address name can't be empty")

    function openAdd(tid) {
        typeId = tid; editSlug = ""; values = ({}); secrets = ({}); secretsSet = []
        testResult = null; error = ""; slugEdited = false
        nameField.text = ""
        open(); nameField.forceActiveFocus()
    }
    function openEdit(item) {
        typeId = item.type; editSlug = item.slug; values = Object.assign({}, item.params); secrets = ({})
        secretsSet = item.secrets_set || []; testResult = null; error = ""
        nameField.text = item.name
        open(); nameField.forceActiveFocus()
    }
    function valueOf(f) {
        if (f.secret) return secrets[f.key] || ""
        return f.key in values ? values[f.key] : f.default
    }
    function setValue(f, v) {
        if (f.secret) { const s = Object.assign({}, secrets); s[f.key] = v; secrets = s }
        else { const o = Object.assign({}, values); o[f.key] = v; values = o }
        testResult = null
    }
    function paramsJson() {
        const o = {}
        for (const f of typeInfo.fields) if (!f.secret) o[f.key] = valueOf(f)
        return JSON.stringify(o)
    }
    function secretsJson() {
        const o = {}
        for (const k in secrets) if (secrets[k] !== "" || !editing) o[k] = secrets[k]
        return JSON.stringify(o)
    }
    function runTest() {
        testing = true
        Qt.callLater(() => {
            const r = JSON.parse(sources.test(typeId, paramsJson(), secretsJson(), editSlug))
            testResult = r.ok ? r.data : { ok: false, problems: [r.error], summary: "" }
            testing = false
        })
    }
    function save() {
        if (slugProblem) { error = slugProblem; return }
        const r = editing
            ? JSON.parse(sources.update(editSlug, nameField.text, paramsJson(), secretsJson()))
            : JSON.parse(sources.add(nameField.text || typeInfo.name, typeId, paramsJson(), secretsJson(), slugValue))
        if (!r.ok) { error = r.error; return }
        saved(r.data.slug)
        close()
    }

    FolderDialog {
        id: folderDlg
        property var field: null
        title: "Choose a folder"
        onAccepted: if (field) dlg.setValue(field, sources.localPath(selectedFolder))
    }
    FileDialog {
        id: fileDlg
        property var field: null
        title: "Choose a file"
        onAccepted: if (field) dlg.setValue(field, sources.localPath(selectedFile))
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 6

        AppLabel {
            visible: !!dlg.typeInfo && dlg.typeInfo.description !== ""
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "muted"
            text: dlg.typeInfo ? dlg.typeInfo.description : ""
        }

        AppLabel { text: "Name"; level: "muted"; Layout.topMargin: 6 }
        AppTextField {
            id: nameField
            objectName: "sourceName"
            Layout.fillWidth: true
            placeholderText: dlg.typeInfo ? dlg.typeInfo.name : ""
            onAccepted: dlg.save()
        }
        AppLabel { text: "Address name"; level: "muted"; Layout.topMargin: 4 }
        AppTextField {
            id: slugField
            Layout.fillWidth: true
            mono: true
            enabled: !dlg.editing
            text: dlg.slugValue
            onTextEdited: dlg.slugEdited = true
        }
        AppLabel {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "caption"
            color: dlg.slugProblem ? theme.c.negative : theme.c.textFaint
            text: dlg.slugProblem || (dlg.editing ? "Sessions refer to this name, so it can't be changed."
                                                  : "Sessions refer to the source by this name.")
        }

        Repeater {
            model: dlg.typeInfo ? dlg.typeInfo.fields : []
            delegate: ColumnLayout {
                id: frow
                required property var modelData
                readonly property var f: modelData
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 3
                AppLabel { text: frow.f.title; level: "muted" }
                Loader {
                    Layout.fillWidth: true
                    property var field: frow.f
                    sourceComponent: frow.f.kind === "bool" ? boolC : frow.f.kind === "choice" ? choiceC
                                   : frow.f.kind === "text" ? textC : numberC
                }
                AppLabel {
                    visible: text !== ""
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    level: "caption"
                    color: theme.c.textFaint
                    text: frow.f.description
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 10
            spacing: 10
            AppButton { text: dlg.testing ? "Testing…" : "Test"; enabled: !dlg.testing && !!dlg.typeInfo; onClicked: dlg.runTest() }
            AppLabel {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                level: "caption"
                visible: dlg.testResult !== null
                color: dlg.testResult && dlg.testResult.ok ? theme.c.positive : theme.c.warning
                text: !dlg.testResult ? "" : dlg.testResult.ok
                      ? "Works" + (dlg.testResult.summary ? ": " + dlg.testResult.summary : "")
                      : dlg.testResult.problems.join("\n") + (dlg.testResult.summary ? "\n" + dlg.testResult.summary : "")
            }
        }
        AppLabel {
            visible: !!dlg.typeInfo && dlg.typeInfo.fields.some(f => f.secret)
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "caption"
            color: theme.c.textFaint
            text: sources.secretStorage
        }
        AppLabel { visible: dlg.error !== ""; text: dlg.error; color: theme.c.negative; level: "caption"; wrapMode: Text.Wrap; Layout.fillWidth: true }
    }

    Component {
        id: textC
        RowLayout {
            spacing: 6
            AppTextField {
                Layout.fillWidth: true
                mono: field.browse !== ""
                echoMode: field.secret ? TextInput.Password : TextInput.Normal
                placeholderText: field.secret && dlg.secretsSet.indexOf(field.key) >= 0 ? "•••••• stored (type to replace)" : ""
                text: String(dlg.valueOf(field) ?? "")
                onTextEdited: dlg.setValue(field, text)
            }
            AppButton {
                visible: field.browse !== ""
                text: "Browse…"
                subtle: true
                onClicked: {
                    const d = field.browse === "file" ? fileDlg : folderDlg
                    d.field = field
                    d.open()
                }
            }
        }
    }
    Component {
        id: boolC
        RowLayout {
            AppSwitch {
                checked: !!dlg.valueOf(field)
                text: checked ? "On" : "Off"
                onToggled: dlg.setValue(field, checked)
            }
        }
    }
    Component {
        id: choiceC
        RowLayout {
            readonly property var items: (field.nullable ? [{ value: null, label: field.null_label }] : []).concat(field.choices)
            AppComboBox {
                Layout.preferredWidth: 320
                model: parent.items
                textRole: "label"
                currentIndex: Math.max(0, parent.items.findIndex(c => c.value === dlg.valueOf(field) || (c.value == null && dlg.valueOf(field) == null)))
                onActivated: dlg.setValue(field, parent.items[currentIndex].value)
            }
        }
    }
    Component {
        id: numberC
        RowLayout {
            AppTextField {
                Layout.preferredWidth: 160
                mono: true
                placeholderText: field.nullable ? field.null_label : ""
                text: dlg.valueOf(field) == null ? "" : String(dlg.valueOf(field))
                validator: RegularExpressionValidator { regularExpression: /^-?\d*[.,]?\d*$/ }
                onEditingFinished: {
                    const v = text.trim() === "" ? null : (field.kind === "int" ? parseInt(text) : parseFloat(text.replace(",", ".")))
                    dlg.setValue(field, v === null || isNaN(v) ? (field.nullable ? null : field.default) : v)
                }
            }
            AppLabel { visible: field.unit !== ""; text: field.unit; level: "muted" }
        }
    }

    footer: [
        Item { Layout.fillWidth: true },
        AppButton { text: "Cancel"; subtle: true; onClicked: dlg.close() },
        AppButton { text: dlg.editing ? "Save" : "Add"; primary: true; enabled: !!dlg.typeInfo && !dlg.slugProblem; onClicked: dlg.save() }
    ]
}
