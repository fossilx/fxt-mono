import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// Moves the one clock every chart follows.
Rectangle {
    implicitHeight: 46
    color: theme.c.surface

    Rectangle { width: parent.width; height: 1; color: theme.c.border }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        spacing: 6

        IconButton { iconName: "step-back"; tip: "Back one step (Shift+Left)"; onClicked: charts.stepBack() }
        IconButton {
            iconName: charts.playing ? "pause" : "play"
            active: charts.playing
            enabled: !charts.atEnd
            tip: charts.playing ? "Pause (Shift+Down)" : "Play (Shift+Down)"
            onClicked: charts.togglePlay()
        }
        IconButton {
            iconName: "step-forward"
            enabled: !charts.atEnd
            tip: "Forward one step (Shift+Right)"
            onClicked: charts.stepForward()
        }

        AppLabel { text: "Step"; level: "muted"; Layout.leftMargin: 10 }
        AppComboBox {
            Layout.preferredWidth: 84
            focusPolicy: Qt.NoFocus
            model: charts.steps
            textRole: "label"
            valueRole: "value"
            currentIndex: charts.steps.findIndex(s => s.value === charts.step)
            onActivated: charts.step = currentValue
        }
        AppLabel { text: "Speed"; level: "muted"; Layout.leftMargin: 10 }
        AppComboBox {
            readonly property var speeds: [0.5, 1, 2, 5, 10, 20]
            Layout.preferredWidth: 104
            focusPolicy: Qt.NoFocus
            model: speeds.map(s => s + " / sec")
            currentIndex: speeds.indexOf(charts.speed)
            onActivated: index => charts.speed = speeds[index]
        }

        Item { Layout.fillWidth: true }

        AppLabel { text: charts.clockUtc; font.family: theme.fonts.mono }
        AppLabel { text: charts.clockNewYork; level: "muted"; font.family: theme.fonts.mono; Layout.leftMargin: 8 }

        Item { Layout.fillWidth: true }

        AppTextField {
            id: when
            Layout.preferredWidth: 170
            mono: true
            placeholderText: "YYYY-MM-DD HH:MM"
            onAccepted: go()
            function go() {
                const problem = charts.goTo(text)
                if (problem) win.toast(problem)
                else { text = ""; focus = false }
            }
        }
        AppButton { text: "Go to"; enabled: when.text !== ""; onClicked: when.go() }
    }
}
