import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "../components"

// The chart's drawing-tool strip (spec 11). Related tools share a button: click uses the
// group's current tool; the corner arrow, a right-click or press-and-hold opens the group.
Item {
    id: strip
    property var panel                       // the ChartPanel
    readonly property QtObject host: panel.host

    readonly property var toolInfo: ({
        "select":    { icon: "cursor",         label: "Select / move",     key: "Esc" },
        "trendline": { icon: "tool-trendline", label: "Trend line",        key: "Alt+T" },
        "ray":       { icon: "tool-ray",       label: "Ray",               key: "" },
        "extline":   { icon: "tool-extline",   label: "Extended line",     key: "" },
        "hline":     { icon: "tool-hline",     label: "Horizontal line",   key: "Alt+H" },
        "vline":     { icon: "tool-vline",     label: "Vertical line",     key: "Alt+V" },
        "channel":   { icon: "tool-channel",   label: "Parallel channel",  key: "Alt+C" },
        "fib":       { icon: "tool-fib",       label: "Fib retracement",   key: "Alt+F" },
        "rect":      { icon: "tool-rect",      label: "Rectangle / zone",  key: "Alt+R" },
        "text":      { icon: "tool-text",      label: "Text",              key: "Alt+N" },
        "measure":   { icon: "tool-measure",   label: "Measure",           key: "Alt+M · Shift+drag" },
        "marker":    { icon: "flag",           label: "Marker (named, linkable)", key: "Alt+K" }
    })
    // the tool each group button currently stands for (last one picked)
    property var groupChoice: ({ lines: "trendline", levels: "channel", shapes: "rect" })

    function tip(kind) {
        const t = toolInfo[kind]
        return t.label + (t.key ? "  ·  " + t.key : "")
    }

    Rectangle {
        anchors.right: parent.right
        width: 1; height: parent.height
        color: theme.c.border
    }

    Flickable {
        anchors.fill: parent
        anchors.topMargin: 2
        contentHeight: column.height + 4
        clip: true
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: column
            x: 3
            spacing: 1

            ToolButton2 { kind: "select" }
            Sep {}
            GroupButton { group: "lines"; tools: ["trendline", "ray", "extline", "hline", "vline"] }
            GroupButton { group: "levels"; tools: ["channel", "fib"] }
            GroupButton { group: "shapes"; tools: ["rect", "text"] }
            ToolButton2 { kind: "marker" }
            ToolButton2 { kind: "measure" }
            Sep {}
            IconButton {
                width: 26; height: 24; iconSize: 16
                iconName: "magnet"
                active: strip.panel.magnet
                tip: strip.panel.magnet ? "Magnet on: points snap to open/high/low/close\nHold Shift to draw freely"
                                        : "Magnet off\nHold Shift to snap once"
                onClicked: strip.panel.setSetting("magnet", !strip.panel.magnet)
            }
            IconButton {
                visible: strip.panel.side === "reveal" && strip.panel.hasCarried
                width: 26; height: visible ? 24 : 0; iconSize: 16
                iconName: "eye"
                active: strip.panel.showCarried
                tip: strip.panel.showCarried ? "Hide the analysis drawings" : "Show the analysis drawings"
                onClicked: strip.panel.setSetting("show_carried", !strip.panel.showCarried)
            }
            Sep {}
            IconButton { width: 26; height: 24; iconSize: 16; iconName: "undo"; tip: "Undo  ·  " + platform.primaryModifier + "+Z"; onClicked: strip.host.undo() }
            IconButton { width: 26; height: 24; iconSize: 16; iconName: "redo"; tip: "Redo  ·  " + platform.primaryModifier + "+Shift+Z"; onClicked: strip.host.redo() }
            IconButton {
                width: 26; height: 24; iconSize: 16
                iconName: "trash"
                tip: "Delete selected drawing  ·  Del"
                enabled: strip.host.hasSelection
                opacity: enabled ? 1 : 0.4
                onClicked: strip.host.deleteSelected()
            }
            IconButton {
                width: 26; height: 24; iconSize: 16
                iconName: "eraser"
                tip: "Clear all drawings on this chart"
                enabled: strip.panel.drawingCount > 0
                opacity: enabled ? 1 : 0.4
                onClicked: strip.panel.clearDrawings()
            }
        }
    }

    component Sep: Item {
        width: 26; height: 7
        Rectangle { anchors.centerIn: parent; width: 18; height: 1; color: theme.c.border }
    }

    component ToolButton2: IconButton {
        property string kind
        width: 26; height: 24; iconSize: 16
        iconName: strip.toolInfo[kind].icon
        tip: strip.tip(kind)
        active: strip.host.activeTool === kind
        onClicked: strip.panel.useTool(kind)
    }

    component GroupButton: IconButton {
        id: gb
        property string group
        property var tools: []
        readonly property string current: strip.groupChoice[group]
        width: 26; height: 24; iconSize: 16
        iconName: strip.toolInfo[current].icon
        tip: strip.tip(current) + "\nRight-click or hold for more"
        active: tools.indexOf(strip.host.activeTool) >= 0
        onClicked: strip.panel.useTool(current)
        onPressAndHold: menu.open()

        // corner arrow: this group has more tools
        Canvas {
            width: 5; height: 5
            anchors { right: parent.right; bottom: parent.bottom; margins: 2 }
            property color c: gb.hovered ? theme.c.text : theme.c.textFaint
            onCChanged: requestPaint()
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                ctx.fillStyle = c
                ctx.beginPath(); ctx.moveTo(5, 0); ctx.lineTo(5, 5); ctx.lineTo(0, 5); ctx.closePath(); ctx.fill()
            }
        }
        MouseArea {                      // right-click, or a click on the corner arrow
            anchors.fill: parent
            acceptedButtons: Qt.RightButton | Qt.LeftButton
            propagateComposedEvents: true
            onPressed: mouse => {
                const corner = mouse.x > width - 9 && mouse.y > height - 9
                if (mouse.button === Qt.RightButton || corner) { menu.open(); mouse.accepted = true }
                else mouse.accepted = false
            }
        }

        Popup {
            id: menu
            x: gb.width + 6
            y: -4
            padding: 4
            background: Rectangle {
                color: theme.c.surfaceAlt
                radius: theme.radius.md
                border.color: theme.c.border
            }
            contentItem: Column {
                spacing: 1
                Repeater {
                    model: gb.tools
                    delegate: AbstractButton {
                        id: item
                        required property string modelData
                        width: 230; height: 28
                        hoverEnabled: true
                        focusPolicy: Qt.NoFocus
                        background: Rectangle {
                            radius: theme.radius.sm
                            color: strip.host.activeTool === item.modelData ? theme.c.accentSoft
                                 : item.hovered ? theme.c.surfaceHover : "transparent"
                        }
                        contentItem: RowLayout {
                            spacing: 8
                            Icon {
                                Layout.leftMargin: 6
                                name: strip.toolInfo[item.modelData].icon
                                size: 16
                                color: strip.host.activeTool === item.modelData ? theme.c.accent : theme.c.text
                            }
                            AppLabel { text: strip.toolInfo[item.modelData].label; Layout.fillWidth: true }
                            AppLabel {
                                text: strip.toolInfo[item.modelData].key
                                level: "faint"
                                Layout.rightMargin: 6
                            }
                        }
                        onClicked: {
                            const g = Object.assign({}, strip.groupChoice)
                            g[gb.group] = item.modelData
                            strip.groupChoice = g
                            menu.close()
                            strip.panel.useTool(item.modelData)
                        }
                    }
                }
            }
        }
    }

    // keep the group buttons showing the tool picked by keyboard shortcut
    Connections {
        target: strip.host
        function onActiveToolChanged() {
            const t = strip.host.activeTool
            const groups = { trendline: "lines", ray: "lines", extline: "lines", hline: "lines", vline: "lines",
                             channel: "levels", fib: "levels", rect: "shapes", text: "shapes" }
            if (groups[t] && strip.groupChoice[groups[t]] !== t) {
                const g = Object.assign({}, strip.groupChoice)
                g[groups[t]] = t
                strip.groupChoice = g
            }
        }
    }
}
