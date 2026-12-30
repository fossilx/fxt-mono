import QtQuick
import QtQuick.Layouts
import FxtShell

// Changes which reference symbols a session has.
Modal {
    id: dialog
    property string slug: ""
    property string problem: ""
    function start(which) {
        const now = home.picked(which)
        slug = which
        problem = now.problem
        picker.trading = now.trading
        picker.downloads = now.downloads
        picker.picked = now.symbols
        picker.reset()
        open()
    }

    title: "Reference symbols"
    width: Math.min(640, parent ? parent.width - 80 : 640)

    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "muted"
        text: "These can be put on a chart next to the ones you trade. Choose them for a chart with a click on its symbol."
    }
    SymbolPicker { id: picker }
    AppLabel { visible: text !== ""; text: dialog.problem; color: theme.c.negative; Layout.fillWidth: true; wrapMode: Text.Wrap }

    footer: [
        Item { Layout.fillWidth: true },
        AppButton { text: "Cancel"; subtle: true; onClicked: dialog.close() },
        AppButton {
            objectName: "saveSymbols"
            text: "Save and open"
            primary: true
            onClicked: {
                dialog.problem = home.changeSymbols(dialog.slug, picker.picked.map(p => p.id))
                if (!dialog.problem) dialog.close()
            }
        }
    ]
}
