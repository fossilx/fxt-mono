import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell
import FxtCharts

Item {
    id: root
    required property var session
    readonly property var player: session.player
    readonly property var review: session.review
    function showShortcuts() { workspace.showShortcuts() }

    // The numbers of a trade or order that can be typed over, two in a row, and a button in the last place.
    component ItemValues: GridLayout {
        id: grid
        property string kind
        property int item
        property var values
        property var fields
        default property alias more: grid.data
        Layout.fillWidth: true
        columns: 2
        columnSpacing: 8
        rowSpacing: 6
        Repeater {
            model: grid.fields
            ColumnLayout {
                id: cell
                required property var modelData
                Layout.fillWidth: true
                Layout.preferredWidth: 1
                spacing: 2
                AppLabel { text: cell.modelData[0]; level: "caption" }
                PriceField {
                    objectName: grid.kind + grid.item + cell.modelData[1]
                    Layout.fillWidth: true
                    implicitWidth: 60
                    value: grid.values[cell.modelData[1]] || ""
                    onCommitted: text => root.session.setValue(grid.kind, grid.item, cell.modelData[1], text)
                }
            }
        }
    }

    Connections {
        target: root.session
        function onMessage(text) { win.toast(text) }
        function onProblem(text) { win.toast(text, "warning") }
        function onNoted(text) { messages.add(text) }
    }
    Connections {
        target: root.player
        function onUndoAsked(clock) {
            undoDialog.clock = clock
            undoDialog.details = root.session.undoneBy(clock)
            undoDialog.open()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            ChartWorkspace {
                id: workspace
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: root.session.charts
                onMessage: (text, level) => win.toast(text, level)
                onCrashed: root.player.pause()

                NoteBox {
                    anchors { bottom: parent.bottom; bottomMargin: 40; horizontalCenter: parent.horizontalCenter }
                    session: root.session
                }
            }

            Rectangle {
                Layout.preferredWidth: Math.max(270, Math.min(340, root.width * 0.2))
                Layout.fillHeight: true
                color: theme.c.surface

                TradesView { visible: root.review.view === "list"; anchors { fill: parent; leftMargin: 1 } review: root.review }
                TradeView { visible: root.review.view === "trade"; anchors { fill: parent; leftMargin: 1 } review: root.review; player: root.player }
                Flickable {
                    visible: root.review.view === ""
                    anchors { fill: parent; leftMargin: 1 }
                    contentHeight: panels.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}

                    ColumnLayout {
                        id: panels
                        width: parent.width
                        spacing: 0

                        TicketPanel { ticket: root.session.ticket }

                        Panel {
                            title: "Open"
                            note: root.session.openIds.length || ""
                            AppLabel { visible: root.session.openIds.length === 0; text: "No open trades"; level: "muted" }
                            Repeater {
                                model: root.session.openIds
                                ColumnLayout {
                                    id: trade
                                    required property int modelData
                                    readonly property var t: root.session.openTrades[String(modelData)] || {}
                                    readonly property string distanceName: t.distanceName || ""
                                    Layout.fillWidth: true
                                    spacing: 6
                                    RowLayout {
                                        Layout.fillWidth: true
                                        AppLabel { text: trade.t.symbol || ""; font.weight: Font.DemiBold }
                                        AppLabel { text: trade.t.side === "buy" ? "Buy" : "Sell"; color: trade.t.side === "buy" ? theme.c.positive : theme.c.negative }
                                        AppLabel { text: trade.t.size || ""; level: "muted"; Layout.fillWidth: true }
                                        AppLabel {
                                            text: trade.t.profit || ""
                                            font.family: theme.fonts.mono
                                            color: trade.t.sign > 0 ? theme.c.positive : trade.t.sign < 0 ? theme.c.negative : theme.c.text
                                        }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        AppLabel { text: "from " + (trade.t.entry || ""); level: "caption"; font.family: theme.fonts.mono; Layout.fillWidth: true }
                                        AppLabel { text: trade.t.distance || ""; level: "caption"; font.family: theme.fonts.mono }
                                        IconButton { objectName: "details" + trade.modelData; iconName: "history"; iconSize: 14; tip: "History and notes"; onClicked: root.review.openTrade(trade.modelData) }
                                    }
                                    AppLabel { objectName: "banked"; visible: text !== ""; text: trade.t.banked || ""; level: "caption" }
                                    ItemValues {
                                        kind: "trade"; item: trade.modelData; values: trade.t
                                        fields: [["Stop", "stop"], ["Target", "target"], ["Trail, " + trade.distanceName, "trail"]]
                                        AppButton {
                                            objectName: "closeTrade" + trade.modelData
                                            Layout.fillWidth: true
                                            Layout.preferredWidth: 1
                                            Layout.alignment: Qt.AlignBottom
                                            text: "Close…"
                                            onClicked: closeDialog.start(trade.modelData)
                                        }
                                    }
                                    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: theme.c.border; visible: trade.modelData !== root.session.openIds[root.session.openIds.length - 1] }
                                }
                            }
                        }

                        Panel {
                            title: "Pending orders"
                            visible: root.session.orderIds.length > 0
                            note: root.session.orderIds.length
                            Repeater {
                                model: root.session.orderIds
                                ColumnLayout {
                                    id: order
                                    required property int modelData
                                    readonly property var o: root.session.orders[String(modelData)] || {}
                                    readonly property string distanceName: o.distanceName || ""
                                    Layout.fillWidth: true
                                    spacing: 6
                                    RowLayout {
                                        Layout.fillWidth: true
                                        AppLabel { text: order.o.symbol || ""; font.weight: Font.DemiBold }
                                        AppLabel { text: (order.o.side === "buy" ? "Buy " : "Sell ") + (order.o.type || ""); color: order.o.side === "buy" ? theme.c.positive : theme.c.negative; Layout.fillWidth: true }
                                        AppLabel { text: order.o.away || ""; level: "caption"; font.family: theme.fonts.mono }
                                    }
                                    ItemValues {
                                        kind: "order"; item: order.modelData; values: order.o
                                        fields: [["Size, lots", "units"], ["Price", "price"], ["Stop", "stop"], ["Target", "target"], ["Trail, " + order.distanceName, "trail"]]
                                        AppButton {
                                            objectName: "cancelOrder" + order.modelData
                                            Layout.fillWidth: true
                                            Layout.preferredWidth: 1
                                            Layout.alignment: Qt.AlignBottom
                                            text: "Cancel order"
                                            onClicked: root.session.cancelOrder(order.modelData)
                                        }
                                    }
                                    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: theme.c.border; visible: order.modelData !== root.session.orderIds[root.session.orderIds.length - 1] }
                                }
                            }
                        }

                        Panel {
                            title: "Account"
                            note: root.session.currency
                            Repeater {
                                model: root.session.account.length
                                RowLayout {
                                    id: figure
                                    required property int index
                                    readonly property var f: root.session.account[index] || { label: "", value: "", sign: 0 }
                                    Layout.fillWidth: true
                                    AppLabel { text: figure.f.label; level: "muted"; Layout.fillWidth: true }
                                    AppLabel {
                                        text: figure.f.value
                                        font.family: theme.fonts.mono
                                        color: figure.f.sign > 0 ? theme.c.positive : figure.f.sign < 0 ? theme.c.negative : theme.c.text
                                    }
                                }
                            }
                        }

                        Panel {
                            title: "Closed"
                            note: root.session.closedSummary
                            AppLabel { visible: root.session.closedTrades.length === 0; text: "No closed trades"; level: "muted" }
                            Repeater {
                                model: root.session.closedTrades
                                ClosedTrade { required property var modelData; t: modelData; onClicked: root.review.openTrade(t.id) }
                            }
                            AppButton {
                                objectName: "allTrades"
                                visible: root.session.closedTrades.length > 0
                                Layout.fillWidth: true
                                focusPolicy: Qt.NoFocus
                                text: "All trades and statistics"
                                onClicked: root.review.openList()
                            }
                        }
                    }
                }
                Rectangle { width: 1; height: parent.height; color: theme.c.border }
            }
        }
        ReplayBar { Layout.fillWidth: true; player: root.player }
    }

    ConfirmDialog {
        id: undoDialog
        property int clock
        objectName: "undoDialog"
        title: "Undo what happened since?"
        text: "Going back undoes everything after that moment. A copy is kept in the session's file, but it no longer counts."
        yes: "Go back and undo"
        onAccepted: root.player.rewind(clock)
    }

    Modal {
        id: closeDialog
        property int trade
        property string problem: ""
        readonly property var t: root.session.openTrades[String(trade)] || {}
        readonly property var part: (t, root.session.closing(trade, closeSize.text))      // again when the trade changes
        function start(id) {
            root.player.pause()              // the price shown is the price you get
            trade = id
            problem = ""
            closeNote.text = ""
            closeSize.text = root.session.lotsOf(id, 100)
            open()
            closeNote.forceActiveFocus()
        }
        function finish() {
            problem = root.session.closeTrade(trade, closeSize.text, closeNote.text)
            if (!problem) close()
        }
        objectName: "closeDialog"
        title: "Close " + (t.symbol || "trade")
        width: Math.min(420, parent ? parent.width - 80 : 420)

        Repeater {
            model: [["Trade", (closeDialog.t.side === "buy" ? "Buy " : "Sell ") + (closeDialog.t.size || "")], ["Entry", closeDialog.t.entry],
                    ["Price now", closeDialog.t.now], ["Result", closeDialog.part.profit + " " + root.session.currency + "  (" + (closeDialog.t.distance || "") + ")"]]
            RowLayout {
                id: line
                required property var modelData
                Layout.fillWidth: true
                AppLabel { text: line.modelData[0]; level: "muted"; Layout.fillWidth: true }
                AppLabel { text: line.modelData[1] || ""; font.family: theme.fonts.mono }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            AppLabel { text: "Close, lots"; level: "muted"; Layout.fillWidth: true }
            Repeater {
                model: [25, 50, 75, 100]
                AppButton {
                    required property int modelData
                    objectName: "close" + modelData
                    focusPolicy: Qt.NoFocus
                    subtle: true
                    leftPadding: 8
                    rightPadding: 8
                    text: modelData === 100 ? "All" : modelData + "%"
                    onClicked: closeSize.text = root.session.lotsOf(closeDialog.trade, modelData)
                }
            }
            AppTextField { id: closeSize; objectName: "closeSize"; mono: true; Layout.preferredWidth: 90; onAccepted: closeDialog.finish() }
        }
        AppTextField { id: closeNote; Layout.fillWidth: true; placeholderText: "Why now? (optional)"; onAccepted: closeDialog.finish() }
        AppLabel { visible: text !== ""; text: closeDialog.problem || (closeDialog.visible ? closeDialog.part.problem : ""); color: theme.c.negative; Layout.fillWidth: true; wrapMode: Text.Wrap }
        footer: [
            Item { Layout.fillWidth: true },
            AppButton { text: "Keep it open"; subtle: true; onClicked: closeDialog.close() },
            AppButton { objectName: "confirmClose"; text: closeDialog.part.all || closeDialog.part.problem ? "Close trade" : "Close " + closeDialog.part.size; primary: true; enabled: closeDialog.part.problem === ""; onClicked: closeDialog.finish() }
        ]
    }
}
