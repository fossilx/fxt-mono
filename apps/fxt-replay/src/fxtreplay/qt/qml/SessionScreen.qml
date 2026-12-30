import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import FxtShell
import FxtCharts

Item {
    id: root
    required property var session
    readonly property var player: session.player
    function showShortcuts() { workspace.showShortcuts() }

    Connections {
        target: root.session
        function onMessage(text) { win.toast(text) }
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
                onMessage: text => win.toast(text)
                onCrashed: root.player.pause()
            }

            Rectangle {
                Layout.preferredWidth: Math.max(270, Math.min(340, root.width * 0.2))
                Layout.fillHeight: true
                color: theme.c.surface

                Flickable {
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
                                        AppLabel { text: trade.t.pips || ""; level: "caption"; font.family: theme.fonts.mono }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        AppLabel { text: "Stop"; level: "caption"; Layout.preferredWidth: 40 }
                                        PriceField { Layout.fillWidth: true; implicitWidth: 80; value: trade.t.stop || ""; onCommitted: text => root.session.setExit(trade.modelData, "stop", text) }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        AppLabel { text: "Target"; level: "caption"; Layout.preferredWidth: 40 }
                                        PriceField { Layout.fillWidth: true; implicitWidth: 80; value: trade.t.target || ""; onCommitted: text => root.session.setExit(trade.modelData, "target", text) }
                                    }
                                    AppButton {
                                        objectName: "closeTrade" + trade.modelData
                                        Layout.fillWidth: true
                                        text: "Close…"
                                        onClicked: closeDialog.start(trade.modelData)
                                    }
                                    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: theme.c.border; visible: trade.modelData !== root.session.openIds[root.session.openIds.length - 1] }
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
                                ColumnLayout {
                                    id: done
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 1
                                    RowLayout {
                                        Layout.fillWidth: true
                                        AppLabel { text: done.modelData.symbol + "  " + (done.modelData.side === "buy" ? "Buy" : "Sell"); Layout.fillWidth: true }
                                        AppLabel {
                                            text: done.modelData.profit
                                            font.family: theme.fonts.mono
                                            color: done.modelData.sign > 0 ? theme.c.positive : done.modelData.sign < 0 ? theme.c.negative : theme.c.text
                                        }
                                    }
                                    AppLabel { text: done.modelData.at + "   " + done.modelData.size + "   " + done.modelData.reason; level: "caption"; Layout.fillWidth: true }
                                }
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
        function start(id) {
            root.player.pause()              // the price shown is the price you get
            trade = id
            problem = ""
            closeNote.text = ""
            open()
            closeNote.forceActiveFocus()
        }
        function finish() {
            problem = root.session.closeTrade(trade, closeNote.text)
            if (!problem) close()
        }
        objectName: "closeDialog"
        title: "Close " + (t.symbol || "trade")
        width: Math.min(420, parent ? parent.width - 80 : 420)

        Repeater {
            model: [["Trade", (closeDialog.t.side === "buy" ? "Buy " : "Sell ") + (closeDialog.t.size || "")], ["Entry", closeDialog.t.entry],
                    ["Price now", closeDialog.t.now], ["Result", (closeDialog.t.profit || "") + " " + root.session.currency + "  (" + (closeDialog.t.pips || "") + ")"]]
            RowLayout {
                id: line
                required property var modelData
                Layout.fillWidth: true
                AppLabel { text: line.modelData[0]; level: "muted"; Layout.fillWidth: true }
                AppLabel { text: line.modelData[1] || ""; font.family: theme.fonts.mono }
            }
        }
        AppTextField { id: closeNote; Layout.fillWidth: true; placeholderText: "Why now? (optional)"; onAccepted: closeDialog.finish() }
        AppLabel { visible: text !== ""; text: closeDialog.problem; color: theme.c.negative; Layout.fillWidth: true; wrapMode: Text.Wrap }
        footer: [
            Item { Layout.fillWidth: true },
            AppButton { text: "Keep it open"; subtle: true; onClicked: closeDialog.close() },
            AppButton { objectName: "confirmClose"; text: "Close trade"; primary: true; onClicked: closeDialog.finish() }
        ]
    }
}
