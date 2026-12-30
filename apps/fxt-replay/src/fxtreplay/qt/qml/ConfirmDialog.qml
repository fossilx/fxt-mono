import QtQuick
import QtQuick.Layouts
import FxtShell

// A question with one way forward and one way out.
Modal {
    id: dialog
    property string text: ""
    property var details: []
    property string yes: "OK"
    property string no: "Cancel"
    property bool danger: false
    signal accepted()
    signal refused()

    width: Math.min(460, parent ? parent.width - 80 : 460)

    AppLabel { Layout.fillWidth: true; wrapMode: Text.Wrap; text: dialog.text }
    Repeater {
        model: dialog.details.slice(0, 8)
        AppLabel { required property string modelData; Layout.fillWidth: true; Layout.leftMargin: 8; text: "•  " + modelData; level: "muted" }
    }
    AppLabel { visible: dialog.details.length > 8; Layout.leftMargin: 8; text: "and " + (dialog.details.length - 8) + " more"; level: "muted" }

    footer: [
        Item { Layout.fillWidth: true },
        AppButton { text: dialog.no; subtle: true; onClicked: { dialog.close(); dialog.refused() } },
        AppButton {
            objectName: "confirmYes"
            text: dialog.yes
            primary: !dialog.danger
            textColor: dialog.danger ? theme.c.negative : theme.c.accentText
            onClicked: { dialog.close(); dialog.accepted() }
        }
    ]
}
