import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// Step, play, speed, clock, go to a date.
Rectangle {
    id: bar
    required property var player
    implicitHeight: 46
    color: theme.c.surface

    Rectangle { width: parent.width; height: 1; color: theme.c.border }
    Rectangle { width: parent.width * bar.player.progress; height: 2; color: theme.c.accent }

    RowLayout {
        anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
        spacing: 6

        IconButton { objectName: "stepBack"; iconName: "step-back"; enabled: !bar.player.atStart; tip: "Back one step (Shift+Left)"; onClicked: bar.player.stepBack() }
        IconButton {
            objectName: "play"
            iconName: bar.player.playing || bar.player.travelling ? "pause" : "play"
            active: bar.player.playing || bar.player.travelling
            enabled: !bar.player.atEnd
            tip: active ? "Pause (Shift+Down)" : "Play (Shift+Down)"
            onClicked: bar.player.travelling ? bar.player.pause() : bar.player.togglePlay()
        }
        IconButton {
            objectName: "stepForward"
            iconName: "step-forward"
            enabled: !bar.player.atEnd && !bar.player.travelling
            tip: "Forward one step (Shift+Right)"
            onClicked: bar.player.stepForward()
        }
        AppLabel { text: "Step"; level: "muted"; Layout.leftMargin: 10 }
        AppComboBox {
            Layout.preferredWidth: 84
            focusPolicy: Qt.NoFocus
            model: bar.player.steps
            textRole: "label"
            currentIndex: bar.player.steps.findIndex(s => s.value === bar.player.step)
            onActivated: index => bar.player.step = bar.player.steps[index].value
        }
        AppLabel { text: "Speed"; level: "muted"; Layout.leftMargin: 10 }
        AppComboBox {
            readonly property var speeds: [0.5, 1, 2, 5, 10, 20]
            Layout.preferredWidth: 104
            focusPolicy: Qt.NoFocus
            model: speeds.map(s => s + " / sec")
            currentIndex: speeds.indexOf(bar.player.speed)
            onActivated: index => bar.player.speed = speeds[index]
        }

        Item { Layout.fillWidth: true }
        AppLabel { text: bar.player.clockUtc; font.family: theme.fonts.mono }
        AppLabel { text: bar.player.clockNewYork; level: "muted"; font.family: theme.fonts.mono; Layout.leftMargin: 8 }
        AppLabel { visible: bar.player.atEnd; text: "End of the session"; color: theme.c.warning; Layout.leftMargin: 8 }
        Item { Layout.fillWidth: true }

        AppTextField {
            id: when
            objectName: "goToText"
            Layout.preferredWidth: 170
            mono: true
            placeholderText: "YYYY-MM-DD HH:MM"
            onAccepted: go()
            function go() {
                const problem = bar.player.goTo(text)
                if (problem) win.toast(problem, "warning")
                else { text = ""; focus = false }
            }
        }
        AppButton { text: "Go to"; enabled: when.text !== ""; onClicked: when.go() }
    }
}
