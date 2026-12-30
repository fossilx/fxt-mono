import QtQuick
import QtQuick.Shapes

// Built-in vector icons (original paths on a 24×24 grid), stroked in a theme color.
// Drawn by the app, so they look the same on every system regardless of installed fonts.
Item {
    id: icon
    property string name: ""
    property color color: theme.c.textMuted
    property real size: 16                 // rendered size in px
    property real strokeWidth: 1.7         // stroke in px at the rendered size
    property bool filled: false            // fill the shape with `color` (e.g. an active star)

    implicitWidth: size
    implicitHeight: size

    readonly property var paths: ({
        "settings": "M9.72 5.38 L10.33 2.55 L13.67 2.55 L14.28 5.38 A7.0 7.0 0 0 1 15.07 5.71 L17.51 4.14 L19.86 6.49 L18.29 8.93 A7.0 7.0 0 0 1 18.62 9.72 L21.45 10.33 L21.45 13.67 L18.62 14.28 A7.0 7.0 0 0 1 18.29 15.07 L19.86 17.51 L17.51 19.86 L15.07 18.29 A7.0 7.0 0 0 1 14.28 18.62 L13.67 21.45 L10.33 21.45 L9.72 18.62 A7.0 7.0 0 0 1 8.93 18.29 L6.49 19.86 L4.14 17.51 L5.71 15.07 A7.0 7.0 0 0 1 5.38 14.28 L2.55 13.67 L2.55 10.33 L5.38 9.72 A7.0 7.0 0 0 1 5.71 8.93 L4.14 6.49 L6.49 4.14 L8.93 5.71 A7.0 7.0 0 0 1 9.72 5.38 Z M15 12 A3 3 0 1 1 9 12 A3 3 0 1 1 15 12 Z",
        "console": "M4 5.5 H20 V18.5 H4 Z M7.5 9.5 L10 12 L7.5 14.5 M12.5 14.5 H16.5",
        "close": "M6.5 6.5 L17.5 17.5 M17.5 6.5 L6.5 17.5",
        "history": "M4.2 12 A8 8 0 1 0 6.5 6.4 M4.5 3.8 V7.8 H8.5 M12 8 V12.2 L14.8 14",
        "copy": "M9 8.5 H19 V20 H9 Z M15 8.5 V4 H5 V15.5 H9",
        "flag": "M6.5 21 V3.8 M6.5 4.5 H17.5 L15.2 8.5 L17.5 12.5 H6.5",
        "search": "M16 10.5 A5.5 5.5 0 1 1 5 10.5 A5.5 5.5 0 1 1 16 10.5 Z M14.4 14.4 L19.5 19.5",
        "reset": "M6.2 8 A7 7 0 1 1 5 12.5 M5.8 3.8 L6.2 8 L10.4 7.6",
        "chevron-down": "M6.5 9.5 L12 15 L17.5 9.5",
        "chevron-up": "M6.5 14.5 L12 9 L17.5 14.5",
        "chevron-right": "M9.5 6.5 L15 12 L9.5 17.5",
        "chevron-left": "M14.5 6.5 L9 12 L14.5 17.5",
        "pencil": "M4.5 19.5 L5.2 15.8 L15.6 5.4 Q17.1 3.9 18.6 5.4 Q20.1 6.9 18.6 8.4 L8.2 18.8 Z M13.8 7.2 L16.8 10.2",
        "columns": "M4 5.5 L20 5.5 L20 18.5 L4 18.5 Z M11 5.5 L11 18.5",
        "check": "M5 12.5 L10 17.5 L19 7",
        "restore-chevrons": "M7 4.5 L12 9.5 L17 4.5 M7 19.5 L12 14.5 L17 19.5",
        "minus": "M6.5 12 L17.5 12",
        "plus": "M12 6.5 L12 17.5 M6.5 12 L17.5 12",
        "star": "M12 3.8 L14.5 9 L20.2 9.6 L15.9 13.4 L17.1 19 L12 16.1 L6.9 19 L8.1 13.4 L3.8 9.6 L9.5 9 Z",
        "eye": "M2.5 12 Q12 3.5 21.5 12 Q12 20.5 2.5 12 Z M15 12 A3 3 0 1 1 9 12 A3 3 0 1 1 15 12 Z",
        "code": "M8.5 7 L3.5 12 L8.5 17 M15.5 7 L20.5 12 L15.5 17",
        "more": "M6 12 L6.01 12 M12 12 L12.01 12 M18 12 L18.01 12",
        "folder": "M3.5 6.5 L9 6.5 L11 8.5 L20.5 8.5 L20.5 18.5 L3.5 18.5 Z",
        "reset-height": "M12 4 L12 20 M8.5 7.5 L12 4 L15.5 7.5 M8.5 16.5 L12 20 L15.5 16.5 M5 12 L8 12 M16 12 L19 12",
        "cursor": "M6.5 4 L6.5 18.5 L10.2 14.9 L12.7 20 L14.9 19 L12.4 13.9 L17.5 13.7 Z",
        "tool-hline": "M3.5 12 L9.5 12 M14.5 12 L20.5 12 M14.5 12 A2.5 2.5 0 1 1 9.5 12 A2.5 2.5 0 1 1 14.5 12 Z",
        "tool-vline": "M12 3.5 L12 9.5 M12 14.5 L12 20.5 M14.5 12 A2.5 2.5 0 1 1 9.5 12 A2.5 2.5 0 1 1 14.5 12 Z",
        "tool-trendline": "M6.9 17.1 L17.1 6.9 M7.5 18.5 A2 2 0 1 1 3.5 18.5 A2 2 0 1 1 7.5 18.5 Z M20.5 5.5 A2 2 0 1 1 16.5 5.5 A2 2 0 1 1 20.5 5.5 Z",
        "tool-ray": "M7.4 16.6 L20 4 M8 18 A2 2 0 1 1 4 18 A2 2 0 1 1 8 18 Z M14.5 4 L20 4 L20 9.5",
        "tool-extline": "M3 21 L7.6 16.4 M10.4 13.6 L13.6 10.4 M16.4 7.6 L21 3 M11 15 A2 2 0 1 1 7 15 A2 2 0 1 1 11 15 Z M17 9 A2 2 0 1 1 13 9 A2 2 0 1 1 17 9 Z",
        "tool-channel": "M3.5 14.5 L14.5 3.5 M9.5 20.5 L20.5 9.5",
        "tool-rect": "M4.5 6.5 L19.5 6.5 L19.5 17.5 L4.5 17.5 Z",
        "tool-text": "M5.5 5.5 L18.5 5.5 M12 5.5 L12 19 M9.5 19 L14.5 19",
        "tool-fib": "M4 5 L20 5 M4 10 L20 10 M4 14 L20 14 M4 19 L20 19 M6.5 19 L17.5 5",
        "tool-measure": "M3.5 15.5 L15.5 3.5 L20.5 8.5 L8.5 20.5 Z M7 12 L9 14 M10 9 L12 11 M13 6 L15 8",
        "magnet": "M6 4.5 L6 12 A6 6 0 0 0 18 12 L18 4.5 L14.5 4.5 L14.5 12 A2.5 2.5 0 0 1 9.5 12 L9.5 4.5 Z M6 8 L9.5 8 M14.5 8 L18 8",
        "eraser": "M14 4.5 L19.5 10 L10 19.5 L4.5 14 Z M9.5 9 L15 14.5 M10 19.5 L19.5 19.5",
        "link": "M10 14 A3.5 3.5 0 0 0 15 14 L18 11 A3.5 3.5 0 0 0 13 6 L11.5 7.5 M14 10 A3.5 3.5 0 0 0 9 10 L6 13 A3.5 3.5 0 0 0 11 18 L12.5 16.5",
        "backlink": "M9.5 7 L5 11.5 L9.5 16 M5 11.5 L14 11.5 A5 5 0 0 1 19 16.5 L19 18",
        "calendar": "M5 5.5 L19 5.5 L19 19.5 L5 19.5 Z M5 9.5 L19 9.5 M9 3.5 L9 7 M15 3.5 L15 7",
        "chart-row": "M4.5 6.5 L19.5 6.5 L19.5 17.5 L4.5 17.5 Z M7 14.5 L10 11 L12.5 13 L17 9",
        "grid": "M4.5 4.5 L10.5 4.5 L10.5 10.5 L4.5 10.5 Z M13.5 4.5 L19.5 4.5 L19.5 10.5 L13.5 10.5 Z M4.5 13.5 L10.5 13.5 L10.5 19.5 L4.5 19.5 Z M13.5 13.5 L19.5 13.5 L19.5 19.5 L13.5 19.5 Z",
        "page": "M6.5 3.5 L14 3.5 L18.5 8 L18.5 20.5 L6.5 20.5 Z M14 3.5 L14 8 L18.5 8",
        "page-visited": "M6.5 3.5 L14 3.5 L18.5 8 L18.5 20.5 L6.5 20.5 Z M14 3.5 L14 8 L18.5 8 M9.5 14 L11.5 16 L15.5 12",
        "sidebar-close": "M4.5 5.5 L19.5 5.5 L19.5 18.5 L4.5 18.5 Z M9.5 5.5 L9.5 18.5 M15.5 9.5 L13 12 L15.5 14.5",
        "sidebar-open": "M4.5 5.5 L19.5 5.5 L19.5 18.5 L4.5 18.5 Z M9.5 5.5 L9.5 18.5 M13 9.5 L15.5 12 L13 14.5",
        "expand": "M14 4.5 L19.5 4.5 L19.5 10 M19.5 4.5 L13.5 10.5 M10 19.5 L4.5 19.5 L4.5 14 M4.5 19.5 L10.5 13.5",
        "trash": "M4.5 7 L19.5 7 M9.5 7 L9.5 4.5 L14.5 4.5 L14.5 7 M6.5 7 L7.5 19.5 L16.5 19.5 L17.5 7 M10.5 10.5 L10.5 16 M13.5 10.5 L13.5 16",
        "undo": "M9 6.5 L4.5 11 L9 15.5 M4.5 11 L14.5 11 Q19.5 11 19.5 15 Q19.5 19 14.5 19 L11 19",
        "redo": "M15 6.5 L19.5 11 L15 15.5 M19.5 11 L9.5 11 Q4.5 11 4.5 15 Q4.5 19 9.5 19 L13 19",
        "play": "M8 5.5 L18.5 12 L8 18.5 Z",
        "pause": "M8.5 6 L8.5 18 M15.5 6 L15.5 18",
        "step-forward": "M6 6 L14.5 12 L6 18 Z M18 6 L18 18",
        "step-back": "M18 6 L9.5 12 L18 18 Z M6 6 L6 18",
        "skip-start": "M12 6.5 L6 12 L12 17.5 M18.5 6.5 L12.5 12 L18.5 17.5",
        "lock": "M8 11 L8 8 Q8 4.5 12 4.5 Q16 4.5 16 8 L16 11 M5.5 11 L18.5 11 L18.5 19.5 L5.5 19.5 Z"
    })

    // Path coordinates are scaled (ShapePath.scale) rather than the item, so clipping by
    // ancestors behaves on every scene-graph backend and the stroke stays in real pixels.
    Shape {
        anchors.fill: parent
        // Curve renderer = crisp GPU antialiasing; the software backend uses the default renderer.
        preferredRendererType: GraphicsInfo.api === GraphicsInfo.Software ? Shape.UnknownRenderer : Shape.CurveRenderer
        ShapePath {
            scale: Qt.size(icon.size / 24, icon.size / 24)
            strokeColor: icon.color
            strokeWidth: icon.strokeWidth
            fillColor: icon.filled ? icon.color : "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: icon.paths[icon.name] || "" }
        }
    }
}
