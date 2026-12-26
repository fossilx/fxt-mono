import QtQuick
import QtQuick.Layouts

// Shown after changing window chrome settings, which only apply to a newly created window.
Modal {
    id: dlg
    title: "Restart to apply"
    width: Math.min(440, parent ? parent.width - 80 : 440)

    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "muted"
        text: app.restartNeeded
              ? "Window style changes take effect when the app restarts. Your settings are saved."
              : "The window is already using these settings, so no restart is needed."
    }

    footer: [
        Item { Layout.fillWidth: true },
        AppButton { text: app.restartNeeded ? "Later" : "OK"; subtle: app.restartNeeded; primary: !app.restartNeeded; onClicked: dlg.close() },
        AppButton { visible: app.restartNeeded; text: "Restart now"; primary: true; onClicked: app.restart() }
    ]
}
