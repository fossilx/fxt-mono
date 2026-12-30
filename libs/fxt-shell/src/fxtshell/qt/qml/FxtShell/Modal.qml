import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Centered, themed dialog over a dimmed backdrop.
Popup {
    id: modal
    property string title: ""
    default property alias body: bodyArea.data
    property alias footer: footerArea.data

    parent: Overlay.overlay
    anchors.centerIn: parent
    // Not a Qt "modal" popup: Qt's modal dimmer covers the whole window, including the
    // transparent margin and the resize grips. The window draws its own backdrop over the
    // frame only (ShellWindow.qml), which blocks clicks on the content but leaves the edges usable.
    modal: false
    dim: false
    focus: true
    padding: 0
    closePolicy: Popup.CloseOnEscape        // outside clicks are handled by the window backdrop
    width: Math.min(560, parent ? parent.width - 80 : 560)
    height: Math.min(implicitHeight, parent ? parent.height - 80 : 700)

    onOpened: win.pushModal(modal)
    onClosed: win.popModal(modal)

    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 100 } }

    background: Rectangle {
        radius: theme.radius.lg
        color: theme.c.surface
        border.color: theme.c.borderStrong
    }

    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 18
            Layout.bottomMargin: 8
            AppLabel { text: modal.title; level: "heading"; Layout.fillWidth: true }
            IconButton { iconName: "close"; iconSize: 14; onClicked: modal.close() }
        }
        Flickable {
            id: bodyFlick
            readonly property bool overflowing: contentHeight > height + 1
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: bodyArea.implicitHeight
            Layout.leftMargin: 18
            Layout.rightMargin: 6
            contentHeight: bodyArea.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            // Always visible whenever the content doesn't fit, so it's clear there's more below.
            ScrollBar.vertical: ScrollBar {
                id: vbar
                policy: bodyFlick.overflowing ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                width: 10
                padding: 2
                contentItem: Rectangle {
                    implicitWidth: 6
                    radius: 3
                    color: vbar.pressed ? theme.c.accent : vbar.hovered ? theme.c.textMuted : theme.c.borderStrong
                }
                background: Rectangle {
                    radius: 5
                    color: theme.c.surfaceAlt
                }
            }

            ColumnLayout {
                id: bodyArea
                // The same with and without the scroll bar: a width that depends on the height can go
                // back and forth forever, because text wraps differently.
                width: parent.width - 12
                spacing: 12
            }
        }
        // Fade at the bottom edge while more content is hidden below.
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 0
            visible: bodyFlick.overflowing && !bodyFlick.atYEnd
            z: 2
            Rectangle {
                anchors.bottom: parent.top
                x: 18
                width: parent.width - 18 - 22
                height: 28
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Qt.alpha(theme.c.surface, 0) }
                    GradientStop { position: 1.0; color: theme.c.surface }
                }
            }
        }
        RowLayout {
            id: footerArea
            Layout.fillWidth: true
            Layout.margins: 18
            Layout.topMargin: 14
            spacing: 8
        }
    }
}
