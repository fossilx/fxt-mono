import QtQuick
import QtQuick.Layouts
import FxtShell

// The top of a view that takes the place of the sidebar's panels.
RowLayout {
    id: bar
    property string title: ""
    signal back()
    Layout.fillWidth: true
    Layout.margins: 8
    spacing: 6
    IconButton { objectName: "back"; iconName: "chevron-left"; tip: "Back"; onClicked: bar.back() }
    AppLabel { text: bar.title; font.weight: Font.DemiBold; Layout.fillWidth: true }
}
