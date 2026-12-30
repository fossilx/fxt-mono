import QtQuick
import QtQuick.Layouts
import FxtShell

// An order on the selected chart's symbol or a chosen one, at the market or at a price.
Panel {
    id: panel
    required property var ticket
    readonly property var v: ticket.view
    readonly property string unitName: v.unitName     // changes less often than `v`, so menus stay open
    readonly property bool buy: v.side === "buy"

    title: "New trade"
    note: open ? "" : v.symbol

    component SideButton: AppButton {
        property string side
        property color tint
        readonly property bool chosen: panel.v.side === side
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        focusPolicy: Qt.NoFocus
        textColor: chosen ? tint : theme.c.textMuted
        background: Rectangle {
            implicitHeight: 34
            radius: theme.radius.md
            color: parent.chosen ? Qt.alpha(parent.tint, 0.16) : parent.hovered ? theme.c.surfaceHover : theme.c.surfaceAlt
            border.color: parent.chosen ? parent.tint : theme.c.border
        }
        onClicked: panel.ticket.setSide(side)
    }
    component Exit: RowLayout {
        id: exit
        property string name
        property string label
        readonly property string price: panel.v[name]
        Layout.fillWidth: true
        AppLabel { text: exit.label; level: "muted"; Layout.preferredWidth: 60 }
        PriceField { objectName: exit.name + "Field"; visible: exit.price !== ""; Layout.fillWidth: true; value: exit.price; onCommitted: text => panel.ticket.setExit(exit.name, text) }
        AppLabel { visible: exit.name === "trail" && exit.price !== ""; text: panel.v.distanceName; level: "muted" }
        IconButton { visible: exit.price !== ""; iconName: "close"; iconSize: 12; tip: "Remove"; onClicked: panel.ticket.setExit(exit.name, "") }
        AppButton { objectName: exit.name + "Add"; visible: exit.price === ""; Layout.fillWidth: true; text: "Add"; subtle: true; focusPolicy: Qt.NoFocus; onClicked: panel.ticket.addExit(exit.name) }
    }
    component Row2: RowLayout {
        property string label
        property string value
        visible: value !== ""
        Layout.fillWidth: true
        AppLabel { text: parent.label; level: "muted"; Layout.fillWidth: true }
        AppLabel { text: parent.value; font.family: theme.fonts.mono }
    }

    component EntryButton: AppButton {
        property bool pending
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        focusPolicy: Qt.NoFocus
        textColor: panel.v.pending === pending ? theme.c.text : theme.c.textMuted
        background: Rectangle {
            implicitHeight: 28
            radius: theme.radius.md
            color: panel.v.pending === parent.pending || parent.hovered ? theme.c.surfaceHover : "transparent"
            border.color: panel.v.pending === parent.pending ? theme.c.borderStrong : theme.c.border
        }
        onClicked: panel.ticket.setPending(pending)
    }

    RowLayout {
        Layout.fillWidth: true
        AppLabel { text: "Symbol"; level: "muted"; Layout.preferredWidth: 60 }
        AppComboBox {
            id: symbols
            readonly property int chosen: Math.max(0, panel.ticket.symbols.findIndex(s => s.id === panel.ticket.chosen))
            objectName: "ticketSymbol"
            Layout.fillWidth: true
            focusPolicy: Qt.NoFocus
            model: panel.ticket.symbols
            textRole: "name"
            noteRole: "note"
            currentIndex: chosen
            onModelChanged: currentIndex = Qt.binding(() => chosen)      // a new list starts at its first row
            onActivated: index => panel.ticket.choose(model[index].id)
        }
    }
    AppLabel {
        objectName: "referenceOnly"
        visible: !panel.v.tradable
        text: panel.v.coming ? "No prices yet" : "Reference only"
        font.weight: Font.DemiBold
    }
    AppLabel {
        visible: !panel.v.tradable
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "muted"
        text: panel.v.coming ? "They are being fetched, or could not be. The messages (Ctrl+J) tell more."
                             : "This symbol can't be traded in this session. Select a chart of one that can, or choose it above."
    }
    ColumnLayout {
        visible: panel.v.tradable
        Layout.fillWidth: true
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            SideButton { objectName: "sellSide"; side: "sell"; tint: theme.c.negative; text: "Sell  " + panel.v.bid }
            SideButton { objectName: "buySide"; side: "buy"; tint: theme.c.positive; text: "Buy  " + panel.v.ask }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            EntryButton { objectName: "atMarket"; pending: false; text: "At market" }
            EntryButton { objectName: "atPrice"; pending: true; text: "At a price" }
        }
        RowLayout {
            visible: panel.v.pending
            Layout.fillWidth: true
            AppLabel { text: "Price"; level: "muted"; Layout.preferredWidth: 60 }
            PriceField { objectName: "priceField"; Layout.fillWidth: true; value: panel.v.price; onCommitted: text => panel.ticket.setPrice(text) }
        }
        RowLayout {
            Layout.fillWidth: true
            AppLabel { text: "Size"; level: "muted"; Layout.preferredWidth: 60 }
            PriceField { objectName: "sizeField"; Layout.fillWidth: true; Layout.minimumWidth: 60; value: String(panel.v.size); onCommitted: text => panel.ticket.setSize(text) }
            AppComboBox {
                readonly property var modes: [{ value: "lots", label: "lots" }, { value: "units", label: panel.unitName }, { value: "risk", label: "% risk" }]
                Layout.preferredWidth: 96
                focusPolicy: Qt.NoFocus
                model: modes
                textRole: "label"
                currentIndex: modes.findIndex(m => m.value === panel.v.mode)
                onActivated: index => panel.ticket.setMode(modes[index].value)
            }
        }
        Exit { name: "stop"; label: "Stop" }
        Exit { name: "target"; label: "Target" }
        Exit { name: "trail"; label: "Trail" }
        AppTextField {
            Layout.fillWidth: true
            placeholderText: "Note (optional)"
            text: panel.v.note
            onEditingFinished: panel.ticket.setNote(text)
        }
        Row2 { label: "Size"; value: panel.v.mode === "risk" ? panel.v.sizeText : "" }
        Row2 { label: "Risk, " + panel.v.currency; value: panel.v.risk }
        Row2 { label: "Reward, " + panel.v.currency; value: panel.v.reward }
        Row2 { label: "Risk : reward"; value: panel.v.ratio }
        AppLabel { visible: text !== ""; text: panel.v.problem; level: "caption"; color: theme.c.warning; Layout.fillWidth: true; wrapMode: Text.Wrap }
        AppButton {
            objectName: "placeTrade"
            Layout.fillWidth: true
            primary: true
            focusPolicy: Qt.ClickFocus           // takes the focus, so a number being typed counts first
            enabled: panel.v.problem === ""
            text: (panel.v.pending ? "Place " + panel.v.side + " " + panel.v.type : panel.buy ? "Buy" : "Sell") + " " + panel.v.sizeText + " " + panel.v.symbol
            onClicked: panel.ticket.place()
        }
    }
}
