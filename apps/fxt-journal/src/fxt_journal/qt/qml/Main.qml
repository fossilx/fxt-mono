import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Window
import "components"

ApplicationWindow {
    id: win
    visible: true
    title: session.isOpen ? JSON.parse(session.infoJson).name + " — fxt-journal" : "fxt-journal"
    width: initialGeometry.width
    height: initialGeometry.height
    minimumWidth: 720
    minimumHeight: 480

    // Chrome is fixed for the lifetime of the window: changing it needs a restart (see RestartPrompt).
    readonly property bool frameless: !startupNativeTitleBar
    readonly property bool maximized: visibility === Window.Maximized || visibility === Window.FullScreen
    // Rounded corners + shadow only when the surface was created with alpha (decided at startup).
    readonly property bool effects: frameless && alphaBuffer
    readonly property int shadowMargin: effects && !maximized ? 10 : 0
    readonly property int frameRadius: effects && !maximized ? 10 : 0

    flags: frameless ? (Qt.Window | Qt.FramelessWindowHint) : Qt.Window
    color: effects ? "transparent" : theme.c.bg
    background: null
    font.family: theme.fonts.ui
    font.pointSize: theme.fonts.uiSize

    function toggleMaximize() {
        if (maximized) showNormal(); else showMaximized()
    }
    // ---- window-drawn modal backdrop (see components/Modal.qml)
    property var modalStack: []
    readonly property var iconPicker: iconPickerDlg     // marker icons (spec 07), used by chart panels
    readonly property var sourcePicker: sourcePickerDlg // the open session's data source (spec 31)
    // open the settings dialog at a section ("data-sources", "plugins", a section id)
    function openSettings(section) {
        if (section === "session-log") settingsDialog.scope = "session"
        settingsDialog.open()
        if (section) Qt.callLater(() => settingsDialog.scrollTo(section))
    }
    property var lastNotesBox: null          // the notes cell pins go into (spec 50); null once destroyed
    function pushModal(m) { modalStack = modalStack.concat([m]) }
    function popModal(m) { modalStack = modalStack.filter(x => x !== m) }

    function toast(text) { toastText.text = text; toastBox.opacity = 1; toastTimer.restart() }

    Component.onCompleted: {
        if (initialGeometry.x !== null && initialGeometry.x !== undefined) {
            x = initialGeometry.x
            y = initialGeometry.y
        }
        if (initialGeometry.maximized)
            showMaximized()
        for (const w of startupWarnings)
            toast(w)
    }
    onClosing: app.saveGeometry(x, y, width, height, maximized)

    // Shadow: plain stacked rounded rectangles (no shader effect), drawn once and only
    // repainted on resize. Each ring adds a little alpha, fading out over the margin.
    Repeater {
        model: win.shadowMargin
        Rectangle {
            required property int index
            anchors.fill: frame
            anchors.margins: -(index + 1)
            radius: frame.radius + index + 1
            color: "transparent"
            border.width: 1
            border.color: Qt.rgba(0, 0, 0, (theme.mode === "dark" ? 0.22 : 0.10) * Math.pow(1 - index / win.shadowMargin, 2))
        }
    }

    Rectangle {
        id: frame
        anchors.fill: parent
        anchors.margins: win.shadowMargin
        radius: win.frameRadius
        color: theme.c.bg
        border.width: win.frameless && !win.maximized ? 1 : 0
        border.color: theme.c.borderStrong
        clip: true

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: frame.border.width
            spacing: 0

            TitleBar {
                Layout.fillWidth: true
                visible: win.frameless
                window: win
                onThemeClicked: themePopup.open()
                onSettingsClicked: settingsDialog.open()
            }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: session.isOpen ? 1 : 0
                HomeScreen { onNewSession: newSessionDialog.open() }
                SessionScreen { id: sessionScreen; objectName: "sessionScreen" }
            }

            StatusBar { Layout.fillWidth: true }
        }

        // Backdrop over the frame only: the shadow margin and resize grips stay reachable.
        Rectangle {
            anchors.fill: parent
            radius: frame.radius
            color: theme.c.backdrop
            opacity: win.modalStack.length > 0 ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 120 } }
            MouseArea {
                anchors.fill: parent
                enabled: parent.visible
                hoverEnabled: true                     // swallow hover so content below doesn't react
                acceptedButtons: Qt.AllButtons
                onWheel: wheel => wheel.accepted = true
                onPressed: mouse => {
                    // the title bar still moves the window; anywhere else closes the top dialog
                    if (win.frameless && mouse.y < 38)
                        win.startSystemMove()
                    else if (win.modalStack.length)
                        win.modalStack[win.modalStack.length - 1].close()
                }
                onDoubleClicked: mouse => { if (win.frameless && mouse.y < 38) win.toggleMaximize() }
            }
        }
    }

    ResizeHandles {
        anchors.fill: parent
        window: win
        enabled: win.frameless && !win.maximized
        shadow: win.shadowMargin
    }

    NewSessionDialog { id: newSessionDialog; objectName: "newSessionDialog" }
    SettingsDialog { id: settingsDialog; objectName: "settingsDialog" }
    IconPicker { id: iconPickerDlg }
    SourcePicker { id: sourcePickerDlg; objectName: "sourcePicker" }
    ThemePopup { id: themePopup; objectName: "themePopup" }
    RestartPrompt { id: restartPrompt; objectName: "restartPrompt" }

    Shortcut { sequence: "Ctrl+,"; enabled: win.modalStack.length === 0; onActivated: settingsDialog.open() }
    Shortcut { sequence: "Ctrl+N"; enabled: win.modalStack.length === 0; onActivated: newSessionDialog.open() }

    // ---- toast
    Rectangle {
        id: toastBox
        z: 100
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 48
        width: Math.min(toastText.implicitWidth + 32, parent.width - 80)
        height: toastText.implicitHeight + 18
        radius: theme.radius.md
        color: theme.c.surfaceAlt
        border.color: theme.c.borderStrong
        opacity: 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        AppLabel {
            id: toastText
            anchors.centerIn: parent
            width: parent.width - 32
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
        }
        Timer { id: toastTimer; interval: 4000; onTriggered: toastBox.opacity = 0 }
    }
}
