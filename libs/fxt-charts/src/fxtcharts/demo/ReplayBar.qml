import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// The demo's playback controls.
Rectangle {
    implicitHeight: 46
    color: theme.c.surface

    Rectangle { width: parent.width; height: 1; color: theme.c.border }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        spacing: 6

        IconButton { iconName: "step-back"; tip: "Back one step (Shift+Left)"; onClicked: player.stepBack() }
        IconButton {
            iconName: player.playing ? "pause" : "play"
            active: player.playing
            enabled: !player.atEnd
            tip: player.playing ? "Pause (Shift+Down)" : "Play (Shift+Down)"
            onClicked: player.togglePlay()
        }
        IconButton {
            iconName: "step-forward"
            enabled: !player.atEnd
            tip: "Forward one step (Shift+Right)"
            onClicked: player.stepForward()
        }

        AppLabel { text: "Step"; level: "muted"; Layout.leftMargin: 10 }
        AppComboBox {
            Layout.preferredWidth: 84
            focusPolicy: Qt.NoFocus
            model: player.steps
            textRole: "label"
            valueRole: "value"
            currentIndex: player.steps.findIndex(s => s.value === player.step)
            onActivated: player.step = currentValue
        }
        AppLabel { text: "Speed"; level: "muted"; Layout.leftMargin: 10 }
        AppComboBox {
            readonly property var speeds: [0.5, 1, 2, 5, 10, 20]
            Layout.preferredWidth: 104
            focusPolicy: Qt.NoFocus
            model: speeds.map(s => s + " / sec")
            currentIndex: speeds.indexOf(player.speed)
            onActivated: index => player.speed = speeds[index]
        }

        Item { Layout.fillWidth: true }

        AppLabel { text: player.clockUtc; font.family: theme.fonts.mono }
        AppLabel { text: player.clockNewYork; level: "muted"; font.family: theme.fonts.mono; Layout.leftMargin: 8 }

        Item { Layout.fillWidth: true }

        AppTextField {
            id: when
            Layout.preferredWidth: 170
            mono: true
            placeholderText: "YYYY-MM-DD HH:MM"
            onAccepted: go()
            function go() {
                const problem = player.goTo(text)
                if (problem) win.toast(problem)
                else { text = ""; focus = false }
            }
        }
        AppButton { text: "Go to"; enabled: when.text !== ""; onClicked: when.go() }
    }
}
