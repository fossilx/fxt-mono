import QtQuick

// Invisible edge and corner grips for the frameless window. The OS performs the resize
// (startSystemResize), which is required on Wayland and keeps native snapping.
//
// Grips are MouseAreas that start the resize on *press*: they take the mouse grab immediately,
// so the title bar's drag handler underneath can never steal it (which made the top edge show
// the resize cursor but then move the window).
Item {
    id: root
    property var window
    property int shadow: 0                  // transparent margin around the frame
    readonly property int inside: 4         // how far a grip reaches into the visible frame
    readonly property int t: shadow + inside
    readonly property int corner: t + 4      // corners reach 8px into the frame: grabbable, but clear of the close button

    component Grip: MouseArea {
        property int edges: 0
        enabled: root.enabled
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        onPressed: root.window.startSystemResize(edges)
    }

    // edges
    Grip { edges: Qt.TopEdge; cursorShape: Qt.SizeVerCursor
        x: root.corner; y: 0; width: parent.width - root.corner * 2; height: root.t }
    Grip { edges: Qt.BottomEdge; cursorShape: Qt.SizeVerCursor
        x: root.corner; y: parent.height - root.t; width: parent.width - root.corner * 2; height: root.t }
    Grip { edges: Qt.LeftEdge; cursorShape: Qt.SizeHorCursor
        x: 0; y: root.corner; width: root.t; height: parent.height - root.corner * 2 }
    Grip { edges: Qt.RightEdge; cursorShape: Qt.SizeHorCursor
        x: parent.width - root.t; y: root.corner; width: root.t; height: parent.height - root.corner * 2 }
    // corners
    Grip { edges: Qt.TopEdge | Qt.LeftEdge; cursorShape: Qt.SizeFDiagCursor
        x: 0; y: 0; width: root.corner; height: root.corner }
    Grip { edges: Qt.TopEdge | Qt.RightEdge; cursorShape: Qt.SizeBDiagCursor
        x: parent.width - root.corner; y: 0; width: root.corner; height: root.corner }
    Grip { edges: Qt.BottomEdge | Qt.LeftEdge; cursorShape: Qt.SizeBDiagCursor
        x: 0; y: parent.height - root.corner; width: root.corner; height: root.corner }
    Grip { edges: Qt.BottomEdge | Qt.RightEdge; cursorShape: Qt.SizeFDiagCursor
        x: parent.width - root.corner; y: parent.height - root.corner; width: root.corner; height: root.corner }
}
