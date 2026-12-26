import QtQuick
import QtQuick.Layouts

Modal {
    id: dlg
    title: "About"
    width: Math.min(440, parent ? parent.width - 80 : 440)

    RowLayout {
        spacing: 14
        Rectangle {
            width: 40; height: 40; radius: 11
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: theme.c.accent }
                GradientStop { position: 1; color: theme.c.positive }
            }
        }
        ColumnLayout {
            spacing: 2
            AppLabel { text: app.name; level: "heading" }
            AppLabel { text: "Version " + app.version; level: "muted" }
        }
    }
    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "muted"
        text: (app.about ? app.about + "\n" : "") + "Fonts: Inter and Fira Code (SIL Open Font License 1.1)."
    }

    footer: [
        Item { Layout.fillWidth: true },
        AppButton { text: "Close"; primary: true; onClicked: dlg.close() }
    ]
}
