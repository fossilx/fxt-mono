import QtQuick
import QtQuick.Layouts
import FxtShell

Modal {
    id: dialog
    property string problem: ""
    property string sourceId: ""
    property var choices: ({ problem: "", symbols: [], currencies: [], downloads: false })
    property int rows: 1
    property int cols: 2
    property var cells: []                   // {symbol, timeframe} for all 16 places; the grid uses the first ones
    // What a chart can show: everything on the trading source, and what was picked from others.
    readonly property var offers: choices.symbols.map(s => Object.assign({ label: s.symbol }, s))
        .concat(picker.picked.filter(p => !choices.symbols.some(s => s.id === p.id)).map(p => Object.assign({ label: p.symbol + "  ·  " + p.sourceName, note: p.origin }, p)))
    property string currency: "USD"
    property var rates: ({})
    readonly property var missing: sourceId && !choices.problem ? home.missingRates(sourceId, currency) : []
    readonly property var symbolYears: cells.length ? offer(cells[0].symbol).years || [] : []

    function start() {
        problem = ""
        nameField.text = ""
        slugField.edited = false
        slugField.text = ""
        currency = "USD"
        rates = {}
        picker.picked = []
        if (!home.sources.some(s => s.id === sourceId)) sourceId = home.sources.length ? home.sources[0].id : ""
        load()
        open()
        nameField.forceActiveFocus()
    }
    // What the source offers, with defaults from it.
    function load() {
        choices = home.choices(sourceId)
        picker.trading = sourceId
        picker.downloads = choices.downloads
        picker.picked = picker.picked.filter(p => p.source !== sourceId)
        picker.reset()
        fit()
        if (symbolYears.length) {
            const last = symbolYears[symbolYears.length - 1]
            startField.text = last + "-01-01"
            endField.text = last + "-12-31"
        }
    }
    function offer(id) { return offers.find(o => o.id === id) || {} }
    function timeframes(id) { const o = offer(id); return o.resolution ? home.timeframes(o.resolution) : [] }
    // Give every place a symbol and a timeframe that exist.
    function fit() {
        const usual = offers.find(o => o.symbol === "EURUSD") || offers[0] || { id: "" }
        const next = []
        for (let i = 0; i < 16; i++) {
            const old = cells[i], symbol = old && offers.some(o => o.id === old.symbol) ? old.symbol : usual.id
            const has = timeframes(symbol).map(t => t.value), defaults = ["240", "60", "15", "5"].filter(t => has.includes(t))
            next.push({ symbol: symbol, timeframe: old && has.includes(old.timeframe) ? old.timeframe : defaults[i % Math.max(1, defaults.length)] || "1D" })
        }
        cells = next
    }
    function setCell(index, key, value) {
        const next = cells.slice()
        next[index] = Object.assign({}, next[index], { [key]: value })
        cells = next
        fit()
    }
    function create() {
        const number = field => field.text.trim() === "" ? NaN : Number(field.text)
        const wrong = [[balance, "The starting balance"], [leverage, "The leverage"], [commission, "The commission"], [history, "The history"]]
            .find(f => isNaN(number(f[0])))
        if (wrong) { problem = wrong[1] + " isn't a number."; return }
        const fixed = {}
        for (const c of missing) if (Number(rates[c]) > 0) fixed[c] = Number(rates[c])
        problem = home.createSession(JSON.stringify({
            name: nameField.text, slug: slugField.text, source: sourceId, start: startField.text, end: endField.text,
            history_days: Math.round(number(history)), rows: rows, cols: cols, charts: cells.slice(0, rows * cols),
            symbols: picker.picked.map(p => p.id),
            account: { balance: number(balance), currency: currency, leverage: number(leverage),
                       commission_per_lot: number(commission), fixed_rates: fixed }
        }))
        if (!problem) close()
    }

    title: "New session"
    width: Math.min(820, parent ? parent.width - 80 : 820)

    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        Field {
            Layout.preferredWidth: 3
            label: "Name"
            AppTextField {
                id: nameField
                objectName: "sessionName"
                Layout.fillWidth: true
                onTextChanged: if (!slugField.edited) slugField.text = home.freeSlug(text)
            }
        }
        Field {
            Layout.preferredWidth: 2
            label: "Slug (its file name)"
            AppTextField { id: slugField; property bool edited: false; Layout.fillWidth: true; mono: true; onTextEdited: edited = text !== "" }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        Field {
            Layout.preferredWidth: 2
            label: "Trade on"
            AppComboBox {
                Layout.fillWidth: true
                model: home.sources
                textRole: "name"
                noteRole: "origin"
                currentIndex: home.sources.findIndex(s => s.id === dialog.sourceId)
                onActivated: index => { dialog.sourceId = home.sources[index].id; dialog.problem = ""; dialog.load() }
            }
        }
        Field { Layout.preferredWidth: 1; label: "First day"; AppTextField { id: startField; objectName: "startDate"; Layout.fillWidth: true; mono: true } }
        Field { Layout.preferredWidth: 1; label: "Last day"; AppTextField { id: endField; objectName: "endDate"; Layout.fillWidth: true; mono: true } }
    }
    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "caption"
        color: dialog.choices.problem ? theme.c.negative : theme.c.textFaint
        text: dialog.choices.problem || (dialog.symbolYears.length ? dialog.offer(dialog.cells[0].symbol).symbol + " has data from " + dialog.symbolYears[0] + " to " + dialog.symbolYears[dialog.symbolYears.length - 1] + "."
            : dialog.choices.downloads ? "The prices are downloaded when the session is created, only for the symbols you choose." : "")
    }

    AppLabel { text: dialog.choices.downloads ? "More symbols" : "Reference symbols"; font.weight: Font.DemiBold; Layout.topMargin: 6 }
    AppLabel {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "caption"
        text: "To look at next to what you trade, from any source. You can change them later."
    }
    SymbolPicker { id: picker; onChanged: dialog.fit() }

    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 6
        spacing: 8
        AppLabel { text: "Charts"; font.weight: Font.DemiBold; Layout.fillWidth: true }
        AppComboBox { Layout.preferredWidth: 70; model: [1, 2, 3, 4]; currentIndex: dialog.rows - 1; onActivated: index => dialog.rows = index + 1 }
        AppLabel { text: dialog.rows === 1 ? "row of" : "rows of"; level: "muted" }
        AppComboBox { Layout.preferredWidth: 70; model: [1, 2, 3, 4]; currentIndex: dialog.cols - 1; onActivated: index => dialog.cols = index + 1 }
    }
    GridLayout {
        Layout.fillWidth: true
        columns: dialog.cols
        columnSpacing: 12
        rowSpacing: 8
        Repeater {
            model: dialog.cells.length ? dialog.rows * dialog.cols : 0
            RowLayout {
                id: cell
                required property int index
                readonly property var chart: dialog.cells[index]
                Layout.fillWidth: true
                spacing: 4
                AppComboBox {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 80
                    Layout.preferredWidth: 100
                    model: dialog.offers
                    textRole: "label"
                    noteRole: "note"
                    currentIndex: dialog.offers.findIndex(o => o.id === cell.chart.symbol)
                    onActivated: index => dialog.setCell(cell.index, "symbol", dialog.offers[index].id)
                }
                AppComboBox {
                    readonly property var timeframes: dialog.timeframes(cell.chart.symbol)
                    Layout.preferredWidth: 84
                    model: timeframes
                    textRole: "label"
                    currentIndex: timeframes.findIndex(t => t.value === cell.chart.timeframe)
                    onActivated: index => dialog.setCell(cell.index, "timeframe", timeframes[index].value)
                }
            }
        }
    }

    AppLabel { text: "Account"; font.weight: Font.DemiBold; Layout.topMargin: 6 }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        Field { label: "Starting balance"; AppTextField { id: balance; text: "10000"; Layout.fillWidth: true; implicitWidth: 100 } }
        Field {
            label: "Currency"
            AppComboBox {
                Layout.fillWidth: true
                implicitWidth: 100
                model: dialog.choices.currencies
                currentIndex: dialog.choices.currencies.indexOf(dialog.currency)
                onActivated: index => dialog.currency = dialog.choices.currencies[index]
            }
        }
        Field { label: "Leverage (x : 1)"; AppTextField { id: leverage; text: "50"; Layout.fillWidth: true; implicitWidth: 100 } }
        Field { label: "Commission per lot"; AppTextField { id: commission; text: "0"; Layout.fillWidth: true; implicitWidth: 100 } }
        Field { label: "History before (days)"; AppTextField { id: history; text: "730"; Layout.fillWidth: true; implicitWidth: 100 } }
    }
    AppLabel {
        visible: dialog.missing.length > 0
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        level: "muted"
        text: "The source can't convert these to " + dialog.currency + ". Give each one's value to trade its pairs, or leave it empty."
    }
    Flow {
        visible: dialog.missing.length > 0
        Layout.fillWidth: true
        spacing: 12
        Repeater {
            model: dialog.missing
            RowLayout {
                id: rate
                required property string modelData
                AppLabel { text: "1 " + rate.modelData + " =" }
                AppTextField { implicitWidth: 90; onTextEdited: dialog.rates[rate.modelData] = text }
                AppLabel { text: dialog.currency; level: "muted" }
            }
        }
    }
    AppLabel { objectName: "sessionProblem"; visible: text !== ""; text: dialog.problem; color: theme.c.negative; Layout.fillWidth: true; wrapMode: Text.Wrap }

    footer: [
        Item { Layout.fillWidth: true },
        AppButton { text: "Cancel"; subtle: true; onClicked: dialog.close() },
        AppButton { objectName: "createSession"; text: "Create and open"; primary: true; enabled: !dialog.choices.problem; onClicked: dialog.create() }
    ]
}
