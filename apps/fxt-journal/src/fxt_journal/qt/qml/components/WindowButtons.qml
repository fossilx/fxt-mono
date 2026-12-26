import QtQuick
import QtQuick.Controls.Basic

// Minimize / maximize / close in one of three styles, chosen by the platform profile:
//   "windows"  – full-height rectangular buttons, red close on hover (Windows 11)
//   "chevrons" – round buttons with chevrons (Firefox/Zen on Linux)
//   "mac"      – traffic lights; glyphs appear when the group is hovered
Item {
    id: root
    property var window
    property string style: "windows"
    property real cornerRadius: 0          // rounds the outer corner button where it meets the window corner
    property int barHeight: 38

    // Size follows the loaded style; no anchors, so switching styles never leaves stale geometry.
    implicitWidth: loader.item ? loader.item.implicitWidth : 0
    implicitHeight: barHeight

    Loader {
        id: loader
        x: 0
        y: Math.round((root.height - height) / 2)
        sourceComponent: root.style === "mac" ? macStyle : root.style === "chevrons" ? chevronStyle : windowsStyle
    }

    // ------------------------------------------------------------------ windows
    Component {
        id: windowsStyle
        Row {
            WindowButton { kind: "minimize"; implicitHeight: root.barHeight; onClicked: root.window.showMinimized() }
            WindowButton {
                kind: root.window.maximized ? "restore" : "maximize"
                implicitHeight: root.barHeight
                onClicked: root.window.toggleMaximize()
            }
            WindowButton {
                kind: "close"
                implicitHeight: root.barHeight
                topRightRadius: root.cornerRadius
                onClicked: root.window.close()
            }
        }
    }

    // ------------------------------------------------------------------ chevrons
    component RoundButton: AbstractButton {
        id: rb
        property string iconName
        implicitWidth: 24
        implicitHeight: 24
        hoverEnabled: true
        focusPolicy: Qt.NoFocus
        background: Rectangle {
            radius: width / 2
            color: rb.down ? theme.c.windowButtonHoverBg
                 : rb.hovered ? theme.c.windowButtonHoverBg : theme.c.windowButtonBg
            Behavior on color { ColorAnimation { duration: 90 } }
        }
        contentItem: Item {
            Icon {
                anchors.centerIn: parent
                name: rb.iconName
                size: 14
                strokeWidth: 1.8
                color: rb.hovered ? theme.c.text : theme.c.textMuted
            }
        }
    }
    Component {
        id: chevronStyle
        Row {
            spacing: 10
            rightPadding: 10
            RoundButton { iconName: "chevron-down"; onClicked: root.window.showMinimized() }
            RoundButton {
                iconName: root.window.maximized ? "restore-chevrons" : "chevron-up"
                onClicked: root.window.toggleMaximize()
            }
            RoundButton { iconName: "close"; onClicked: root.window.close() }
        }
    }

    // ------------------------------------------------------------------ mac
    component Light: AbstractButton {
        id: light
        property color fill
        property string iconName
        property bool showGlyph: false
        implicitWidth: 12
        implicitHeight: 12
        focusPolicy: Qt.NoFocus
        background: Rectangle {
            radius: 6
            color: light.down ? Qt.darker(light.fill, 1.15) : light.fill
            border.width: 0.5
            border.color: Qt.darker(light.fill, 1.25)
        }
        contentItem: Item {
            Icon {
                anchors.centerIn: parent
                visible: light.showGlyph
                name: light.iconName
                size: 10
                strokeWidth: 1.4
                color: theme.c.macGlyph
            }
        }
    }
    Component {
        id: macStyle
        Row {
            id: lights
            spacing: 8
            leftPadding: 2
            rightPadding: 6
            HoverHandler { id: lightsHover }
            Light { fill: theme.c.macClose; iconName: "close"; showGlyph: lightsHover.hovered; onClicked: root.window.close() }
            Light { fill: theme.c.macMinimize; iconName: "minus"; showGlyph: lightsHover.hovered; onClicked: root.window.showMinimized() }
            Light { fill: theme.c.macZoom; iconName: "plus"; showGlyph: lightsHover.hovered; onClicked: root.window.toggleMaximize() }
        }
    }
}
