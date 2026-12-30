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
    property string pricesId: ""             // where a broker without prices gets them
    property var priceSources: []
    readonly property var trade: choices.symbols.filter(s => picker.picked.some(p => p.id === s.id))
    // What a chart can begin with: what will be traded. Any other symbol can be chosen on the chart itself.
    readonly property var offers: trade.length ? trade : choices.symbols
    property string currency: "USD"
    property var rates: ({})
    readonly property var missing: sourceId && !choices.problem ? home.missingRates(sourceId, pricesId, currency) : []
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
        chooseSource(sourceId)
        open()
        nameField.forceActiveFocus()
    }
    function chooseSource(id) {
        sourceId = id
        problem = ""
        priceSources = home.priceSources(id)
        if (!priceSources.some(s => s.id === pricesId)) pricesId = priceSources.length ? priceSources[0].id : ""
        load()
    }
    // What the source offers, with defaults from it.
    function load() {
        choices = home.choices(sourceId, pricesId)
        picker.picked = []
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
            name: nameField.text, slug: slugField.text, source: sourceId, prices: pricesId, start: startField.text, end: endField.text,
            history_days: Math.round(number(history)), rows: rows, cols: cols, charts: cells.slice(0, rows * cols),
            trade: picker.picked.map(p => p.id),
            account: { balance: number(balance), currency: currency, leverage: number(leverage),
                       commission_per_lot: number(commission), fixed_rates: fixed }
        }))
        if (!problem) close()
    }

    title: "New session"
    width: Math.min(820, parent ? parent.width - 80 : 820)

    Section {
        title: "Session"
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
    }

    Section {
        title: "Trading"
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Field {
                Layout.preferredWidth: 1
                label: "Trade on"
                AppComboBox {
                    objectName: "tradeOn"
                    Layout.fillWidth: true
                    model: home.sources
                    textRole: "name"
                    noteRole: "origin"
                    currentIndex: home.sources.findIndex(s => s.id === dialog.sourceId)
                    onActivated: index => dialog.chooseSource(home.sources[index].id)
                }
            }
            Field {
                visible: dialog.priceSources.length > 0
                Layout.preferredWidth: 1
                label: "Prices from"
                AppComboBox {
                    objectName: "pricesFrom"
                    Layout.fillWidth: true
                    model: dialog.priceSources
                    textRole: "name"
                    noteRole: "origin"
                    currentIndex: dialog.priceSources.findIndex(s => s.id === dialog.pricesId)
                    onActivated: index => { dialog.pricesId = dialog.priceSources[index].id; dialog.problem = ""; dialog.load() }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Field { Layout.preferredWidth: 1; label: "First day"; AppTextField { id: startField; objectName: "startDate"; Layout.fillWidth: true; mono: true } }
            Field { Layout.preferredWidth: 1; label: "Last day"; AppTextField { id: endField; objectName: "endDate"; Layout.fillWidth: true; mono: true } }
            Field { Layout.preferredWidth: 1; label: "History before (days)"; AppTextField { id: history; text: "730"; Layout.fillWidth: true; mono: true } }
        }
        AppLabel {
            visible: text !== ""
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            level: "caption"
            color: dialog.choices.problem ? theme.c.negative : theme.c.textFaint
            text: dialog.choices.problem || (dialog.symbolYears.length ? dialog.offer(dialog.cells[0].symbol).symbol + " has data from " + dialog.symbolYears[0] + " to " + dialog.symbolYears[dialog.symbolYears.length - 1] + "." : "")
        }
        Field {
            visible: dialog.choices.symbols.length > 0
            label: "Symbols to trade"
            hint: picker.picked.length ? "Pairs that are needed to convert their money are added."
                : dialog.choices.downloads ? "None chosen: those on the charts below. Only what is chosen gets downloaded."
                : "None chosen: all " + dialog.choices.symbols.length + "."
            SymbolPicker {
                id: picker
                among: dialog.choices.symbols
                placeholder: "Find a symbol, like EURUSD"
                onChanged: dialog.fit()
            }
        }
    }

    Section {
        title: "Charts"
        note: "Any symbol of any source can be chosen on a chart later."
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            AppLabel { text: "Grid"; level: "muted" }
            AppComboBox { Layout.preferredWidth: 70; model: [1, 2, 3, 4]; currentIndex: dialog.rows - 1; onActivated: index => dialog.rows = index + 1 }
            AppLabel { text: dialog.rows === 1 ? "row of" : "rows of"; level: "muted" }
            AppComboBox { Layout.preferredWidth: 70; model: [1, 2, 3, 4]; currentIndex: dialog.cols - 1; onActivated: index => dialog.cols = index + 1 }
            Item { Layout.fillWidth: true }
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
                        textRole: "symbol"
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
    }

    Section {
        title: "Account"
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
    }
    AppLabel { objectName: "sessionProblem"; visible: text !== ""; text: dialog.problem; color: theme.c.negative; Layout.fillWidth: true; wrapMode: Text.Wrap }

    footer: [
        Item { Layout.fillWidth: true },
        AppButton { text: "Cancel"; subtle: true; onClicked: dialog.close() },
        AppButton { objectName: "createSession"; text: "Create and open"; primary: true; enabled: !dialog.choices.problem; onClicked: dialog.create() }
    ]
}
