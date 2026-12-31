# fxt-replay: spec (draft 2)

An app to replay market history, place simulated trades, and review how they were managed.
Built on `fxt-shell` (window), `fxt-charts` (charts) and, for one of its data sources, `fxt-lake`.

## 1. Words

| word | meaning |
|---|---|
| source | a configured place bars come from, e.g. "my lake, Dukascopy, forex" |
| trading source | the one source of a session that sets its clock and that trades fill on |
| reference source | any other source in a session; its symbols can be charted, not traded |
| market | a kind of thing to trade, with its own rules for sizes, distances and margin: forex, metals |
| broker | a source that says what can be traded and on which terms; it may have no prices of its own |
| session | one practice run: its sources, a time range, an account, charts, trades and notes |
| now | the session's clock; nothing later than it is ever shown or used |
| order | a request to enter: market, limit or stop |
| trade | a filled entry, tracked separately even when there are several on one symbol |
| change | one recorded edit to a trade or order, with its time, old and new values, and a note |

## 2. Sessions

**Creating one** asks, in four parts, for: name and slug (filled in from the name, editable); what to trade,
which is the trading source, `replay-start`, `replay-end`, how much history, and the symbols (none chosen means
all, or for a source that downloads, those on the charts); the chart grid (rows x columns, up to 4 x 4) with a
symbol and timeframe per chart; and the account. The source supplies the choices: symbols, years, timeframes.
A broker without prices also asks which source to take them from.

- The charts also show history from before `replay-start`, so indicators have something to work with.
- The end can be moved later. Reaching it pauses playback; open trades stay open.
- Each session is one SQLite file, `<slug>.fxr`, saved as you go. It remembers the clock, chart
  layout, indicators and drawings. It stores a copy of its sources' settings, and opening it reports a
  source that is missing or changed.
- The charts' own symbol search lists the symbols of every source, under the names the user gave them.
  Choosing one that the session doesn't have yet adds it, and it stays. One of the trading source can then be
  traded too, if it is of a kind that can.
- Reference symbols can also be changed from the menu. Without a reference source a session still opens, with those
  charts empty; without its trading source it doesn't.
- No address bar for now. The slug is there so notes can use links like `fxt://my-session/trade/12` later.

## 3. Data

- Charts, trades and saved layouts name a symbol with its source, `lake:EURUSD`, so the same symbol can
  come from several.
- Each symbol has its own finest resolution, which sets its lowest timeframe; the trading source's sets
  the smallest step. Each also says if it can be traded, and in which market. For now
  that is only true of currency pairs and of gold, silver, platinum and palladium.
- A bar shows once it is over: a source with daily bars shows a day at 00:00 UTC of the next.
- A source may give ticks too.
- What a source can be used for depends on what it offers: bars for charts, bids and asks to trade at, ticks.
- **Downloads.** A source can fetch its prices from elsewhere. That happens when a session is created or
  opened, with the progress at the top of the window, or when a chart asks for a new symbol. That chart then
  waits while the replay goes on. If the source can't, the chart stays empty and the messages say why. Only the symbols chosen
  for the session are fetched, plus the pairs that convert their money. They are kept in a cache folder
  that sessions share. A download can be stopped and goes on where it was.
- Charts always use bars. Ticks are read only for the few minutes where they decide a fill.
- Candles show mid, bid or ask (a source setting; default mid). Fills always use bid and ask.
- A source without bid and ask uses a fixed spread, in pips, from its settings.
- Sources so far: the fxt lake, Dukascopy (downloads), and synthetic data.
- Live sources come later. They would supply the same kind of feed, with the clock moved by arriving
  data. The session form shows "Live" as unavailable.

## 4. Trading

**Entries.** Market, limit and stop. Size in lots, units or % risk (which needs a stop). Optional stop
loss, take profit and trailing stop. Size is stored in units.

**Metals.** A unit is a troy ounce and a lot 100 of them, 5,000 for silver, unless the broker says otherwise.
Distances are shown in the money of the price: people call both 0.10 and 0.01 a pip of gold. Margin is the value
of the metal divided by the leverage.

**Changes.** On a pending order: price, size, stop, target, cancel. On a trade: stop, target, trailing
distance, partial close, full close. A trade's entry price and symbol can't change, and adding to a
position is a new trade. Lines on the charts can be dragged; the result is the same change as typing it.
Moving an order's price takes its stop and target along. The trailing distance is typed in pips.

The user chooses between the market and a price. Which side of the market the price is on makes it a limit
or a stop order, and the screen says which. Once placed, an order keeps its type.

**Notes.** Every change offers a note. After a drag, a typed change or a cancelled order, a small note box
appears on the charts. Ignored, it leaves after 12 seconds, so replay isn't interrupted. Closing always opens a dialog with the entry, current profit or loss, and
notes. Trades also have tags.

**Fills**, checked on every base bar as the clock moves:

1. Buys fill at the ask and sells at the bid. Closing does the opposite.
2. A limit or target fills at its price, or better if the market gapped past it.
3. A stop fills at its price, or worse if the market gapped past it.
4. If one bar could trigger both the stop and the target, ticks decide. Without ticks the stop is
   assumed to come first and the trade is flagged "ambiguous".
5. A trailing stop is checked against a bar before that bar may move it. If the bar then closes past the
   moved stop, the trade closes at the bar's close. Both are flagged where ticks could say otherwise.
6. An order and its own stop or target can be hit in the same bar. What must have come after the entry
   counts. A target that may have been reached before the entry doesn't; the trade stays open, flagged.
7. An order that fills already past its own stop closes at once at the market's price.

**Closed markets.** Nothing can be opened or closed at the market while a symbol's market is closed, and the
message says when its next price comes. Orders at a price, stops and targets can still be set. Half an hour
or more without prices counts as closed, so the hours come from the source itself: weekends, holidays and gold's daily
break need no calendar. After a break, trading starts when the first bar is over, since only then is a price known.

**Opposite trades** on the same symbol are blocked, as US forex brokers generally do. Pending orders in
both directions are allowed (a breakout pair), but one that is reached while an opposite trade is open is
cancelled.

**Account.** One per session: starting balance (default 10,000 USD), currency, leverage (default 50:1; a
symbol can have its own) and commission per lot, paid when opening and again when closing (default 0).
More realistic trading costs come with backtesting. Profit in another currency is
converted at the current rate from the same source. If the source lacks that pair, creating the
session asks for a fixed rate. Used margin is shown but not enforced at
first: no margin calls or refused orders. Overnight interest isn't included.

**Statistics** come in two separate groups:

- *Account now*, with the open trades: balance, equity, profit or loss of open trades, used and free margin,
  margin level, what would be lost if every stop were hit, and how many trades have no stop. What a partly
  closed trade has already earned is shown here too.
- *Completed trades*: count, win rate, average win and loss, profit factor, average per trade, largest
  drawdown, commission, and how many were ambiguous. A trade counts here once all of it is closed.

**Rewinding** past a fill or change asks first, then undoes everything after that time. What was
undone is kept in the session file and can be viewed, but no longer counts.

## 5. Screens

**Home:** sources (add, edit, test) and sessions (open, create, duplicate, delete).

**Session:** charts on the left, about 80%, and a sidebar on the right with panels that fold:

- **Session:** source, progress
- **Account:** the "account now" figures above
- **New trade:** symbol (follows the selected chart unless one is chosen), direction, order type, size, stop, target; shows
  the risk in money and the risk/reward ratio
- **Open:** trades with live profit or loss; edit or close all or part from here
- **Pending orders:** edit or cancel from here; hidden when there are none
- **Closed:** past trades and the "completed trades" figures

Below the charts: step, play, speed, go to date. Selecting a trade puts its history of changes
and notes in place of the sidebar, and its lines and markers on the charts. A closed trade also scrolls the
charts to its time; going back returns them to now. Notes and tags can be added and edited afterwards.

The list of closed trades has a filter that looks for words in the symbol, direction, result (win or loss),
way of closing, tags and notes. The statistics are about the trades it leaves. "R" is the result as a multiple
of the first risk: the distance from the entry to the first stop, without commission.

## 6. Plugins

A Python file or package in the plugins folder, as in fxt-journal. A plugin can add source types and
indicators; later also themes and strategies. The app's own sources are plugins too. `PLUGINS.md` is the guide.

- A file with only indicator classes is a plugin as it is.
- Indicators are tried out on made-up prices when they load. One that changes earlier values when new bars
  arrive is refused, because it would show the future.
- A plugin that fails to load is reported and skipped, or stays at the version that last worked.
- Plugins can be reloaded without a restart. The charts keep their layout.

## 7. Code layout

```
src/fxtreplay/
    trading/    orders, trades, fills, account          no Qt, no files, no charts
    sources/    source contract, downloading, lake, Dukascopy, synthetic    no Qt
    plugins.py  plugin API and loader                   no Qt
    sessions/   session file, undo on rewind            no Qt
    app.py      ReplayApp: the one interface the UI uses  no Qt
    qt/         bridges and QML
```

`trading/` takes commands and prices and returns events. A backtest would drive it the same way with a
strategy in place of the user, so it must never depend on the interface.

## 8. Order of work

1. `trading/`, with thorough tests of the fill rules (done)
2. `sources/` and `sessions/` (done)
3. Home and session screens; market orders, lines, closing (done)
4. Several sources in a session, source plugins, downloads (done)
5. Limit and stop entries, trailing stops, partial closes, notes after a change (done)
6. Closed trades, statistics, trade history, tags (done)
7. Other kinds of plugins: indicators (done), themes, strategies

8. Roles for sources, markets, the message panel, and new symbols while a session is open (done)
9. A new session form in sections; brokers that have no prices of their own (done)
10. A second market: gold and other metals (done)

Later: detached chart windows, backtesting, live sources, links in notes.

## 9. Decided

2026-12-26:

- A new account starts with 10,000 USD and no commission.
- Candles show mid prices by default. (MetaTrader draws bid prices; the source setting can match that.)
- One account per session, with nothing carried over between sessions.
- Open trades have their own figures, separate from the statistics of completed trades.

2026-12-29:

- A session has one trading source and any number of reference sources, all loaded as plugins.

2026-12-30:

- The app's sources are called fxt:lake, fxt:synthetic and dukascopy-python. A source type can say that its
  prices are "local" or from the "web", which is shown softly behind the name. Sessions show a source's
  current name.
- Messages to the user are kept in a panel above the status bar (Ctrl+J), part of `fxt-shell`.
- Prices may be downloaded during a replay, for a symbol that a chart asks for.
