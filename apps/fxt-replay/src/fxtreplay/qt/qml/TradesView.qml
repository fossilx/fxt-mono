import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell

// Every closed trade, or those the filter leaves, with their statistics.
ColumnLayout {
    id: root
    required property var review
    spacing: 0

    BackBar { title: "Closed trades"; onBack: root.review.back() }
    AppTextField {
        objectName: "tradeFilter"
        Layout.fillWidth: true
        Layout.leftMargin: 14
        Layout.rightMargin: 14
        Layout.bottomMargin: 10
        placeholderText: "Filter: symbol, buy, win, stop, a tag…"
        text: root.review.filter
        onTextEdited: root.review.setFilter(text)
    }
    ListView {
        id: list
        Layout.fillWidth: true
        Layout.leftMargin: 10                            // and 4 more, where a row's highlight goes
        Layout.fillHeight: true
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        model: root.review.trades
        spacing: 10
        header: ColumnLayout {
            x: 4
            width: list.width - 18
            spacing: 6
            Repeater {
                model: root.review.stats
                RowLayout {
                    id: figure
                    required property var modelData
                    Layout.fillWidth: true
                    AppLabel { text: figure.modelData.label; level: "muted"; Layout.fillWidth: true }
                    AppLabel {
                        text: figure.modelData.value
                        font.family: theme.fonts.mono
                        color: figure.modelData.sign > 0 ? theme.c.positive : figure.modelData.sign < 0 ? theme.c.negative : theme.c.text
                    }
                }
            }
            AppLabel { visible: list.count === 0; text: root.review.filter ? "No closed trade has all of this." : "No closed trades"; level: "muted" }
            Rectangle { Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 10; implicitHeight: 1; color: theme.c.border }
        }
        delegate: ClosedTrade {
            required property var modelData
            t: modelData
            width: list.width - 18
            leftPadding: 4
            onClicked: root.review.openTrade(t.id)
        }
        footer: Item { height: 14 }
    }
}
