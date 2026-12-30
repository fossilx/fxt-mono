import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window

// The window every fxt app shares: frame, title bar, status bar, dialogs, toasts. The app's own
// QML is loaded into the middle (`contentUrl`). Its root item may define any of these:
//
//     property string windowTitle          shown before the app name in the window title
//     property Component appMenu           an AppMenuBar; leave it out for an app without a menu
//     property Component titleBarContent   placed in the title bar, after the app name
//     property Component statusBarContent  placed in the status bar, before the version
//     function homeClicked()               called when the app name is clicked
//
// Everything below the window can use `win`: win.toast(text, level), win.openSettings(sectionId), and the
// ready-made menu entries in win.actions: preferences, theme, messages, fullScreen, about, quit. Their shortcuts
// work whether or not the app has a menu.
ApplicationWindow {
    id: win
    visible: true
    title: content && content.windowTitle ? content.windowTitle + " — " + app.name : app.name
    readonly property Item content: contentLoader.item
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
    property bool maximizedBefore: false     // what leaving full screen goes back to
    function toggleFullScreen() {
        if (visibility !== Window.FullScreen) {
            maximizedBefore = visibility === Window.Maximized
            showFullScreen()
        } else if (maximizedBefore) showMaximized()
        else showNormal()
    }

    readonly property Component appMenu: content && content.appMenu ? content.appMenu : null
    readonly property QtObject actions: QtObject {
        readonly property Action preferences: Action {
            text: "&Preferences…"; shortcut: "Ctrl+,"
            enabled: win.modalStack.length === 0
            onTriggered: win.openSettings()
        }
        readonly property Action theme: Action {
            text: "&Theme…"
            enabled: win.modalStack.length === 0
            onTriggered: themePopup.open()
        }
        readonly property Action messages: Action {
            text: "&Messages"; shortcut: "Ctrl+J"; checkable: true; checked: messages.open
            onTriggered: {
                messages.open = !messages.open
                checked = Qt.binding(() => messages.open)       // the click replaced the binding
            }
        }
        readonly property Action fullScreen: Action {
            text: win.visibility === Window.FullScreen ? "Exit &full screen" : "&Full screen"; shortcut: "F11"
            onTriggered: win.toggleFullScreen()
        }
        readonly property Action about: Action {
            text: "&About " + app.name
            enabled: win.modalStack.length === 0
            onTriggered: aboutDialog.open()
        }
        readonly property Action quit: Action {
            text: "E&xit"; shortcut: "Ctrl+Q"
            onTriggered: win.close()             // the normal way out, so the window's size is saved
        }
    }
    // ---- window-drawn modal backdrop (see Modal.qml)
    property var modalStack: []
    // open the settings dialog, optionally at a section
    function openSettings(section) {
        settingsDialog.open()
        if (section) Qt.callLater(() => settingsDialog.scrollTo(section))
    }
    function pushModal(m) { modalStack = modalStack.concat([m]) }
    function popModal(m) { modalStack = modalStack.filter(x => x !== m) }

    // Show it for a moment, and keep it among the messages. `level`: "info" | "warning" | "error"
    function toast(text, level) {
        messages.add(text, level || "info")
        if (messages.open) return            // it is on the screen already
        toastText.text = text
        toastBox.opacity = 1
        toastTimer.restart()
    }

    Component.onCompleted: {
        if (initialGeometry.x !== null && initialGeometry.x !== undefined) {
            x = initialGeometry.x
            y = initialGeometry.y
        }
        if (initialGeometry.maximized)
            showMaximized()
        if (startupWarnings.length)
            toast(startupWarnings.join("\n"), "warning")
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
                menu: win.frameless ? win.appMenu : null
                extra: win.content && win.content.titleBarContent ? win.content.titleBarContent : null
                onHomeClicked: if (win.content && win.content.homeClicked) win.content.homeClicked()
                onThemeClicked: themePopup.open()
                onSettingsClicked: settingsDialog.open()
            }

            // With the system's title bar there's nowhere above to put the menu, so it gets a row.
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 32
                visible: !win.frameless && win.appMenu !== null
                color: theme.c.titleBar
                Loader {
                    x: 6
                    anchors.verticalCenter: parent.verticalCenter
                    sourceComponent: win.frameless ? null : win.appMenu
                }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.c.border }
            }

            Loader {
                id: contentLoader
                Layout.fillWidth: true
                Layout.fillHeight: true
                source: contentUrl
            }

            MessagePanel {
                objectName: "messagePanel"
                Layout.fillWidth: true
                most: frame.height / 2
                visible: messages.open
            }

            StatusBar {
                Layout.fillWidth: true
                extra: win.content && win.content.statusBarContent ? win.content.statusBarContent : null
            }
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

    SettingsDialog { id: settingsDialog; objectName: "settingsDialog" }
    ThemePopup { id: themePopup; objectName: "themePopup" }
    AboutDialog { id: aboutDialog; objectName: "aboutDialog" }
    RestartPrompt { id: restartPrompt; objectName: "restartPrompt" }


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
