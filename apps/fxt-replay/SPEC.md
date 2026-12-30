# fxt-replay: spec (draft 2)

An app to replay market history, place simulated trades, and review how they were managed.
Built on `fxt-shell` (window), `fxt-charts` (charts) and, for its data source, `fxt-lake`.

## 1. Words

| word | meaning |
|---|---|
| source | a configured place bars come from, e.g. "my lake, Dukascopy, forex" |
| session | one practice run: a source, a time range, an account, charts, trades and notes |
| now | the session's clock; nothing later than it is ever shown or used |
| order | a request to enter: market, limit or stop |
| trade | a filled entry, tracked separately even when there are several on one symbol |
| change | one recorded edit to a trade or order, with its time, old and new values, and a note |

## 2. Sessions

**Creating one** asks for: name, slug (filled in from the name, editable), source, `replay-start`,
`replay-end`, chart grid (rows x columns, up to 4 x 4), a symbol and timeframe per chart, and the
account. The source supplies the choices: symbols, years, timeframes.

- The charts also show history from before `replay-start`, so indicators have something to work with.
- The end can be moved later. Reaching it pauses playback; open trades stay open.
- Each session is one SQLite file, `<slug>.fxr`, saved as you go. It remembers the clock, chart
  layout, indicators and drawings. It stores a copy of the source's settings, and opening it reports a
  source that is missing or changed.
- No address bar for now. The slug is there so notes can use links like `fxt://my-session/trade/12` later.

## 3. Data

- A source gives bars at its finest resolution, and ticks if it has them. That resolution sets the
  lowest timeframe and the smallest step.
- Charts always use bars. Ticks are read only for the few minutes where they decide a fill.
- Candles show mid, bid or ask (a source setting; default mid). Fills always use bid and ask.
- A source without bid and ask uses a fixed spread, in pips, from its settings.
- First sources: the fxt lake, and synthetic data. The source contract starts from fxt-journal's.
- Live sources come later. They would supply the same kind of feed, with the clock moved by arriving
  data. The session form shows "Live" as unavailable.

## 4. Trading

**Entries.** Market, limit and stop. Size in lots, units or % risk (which needs a stop). Optional stop
loss, take profit and trailing stop. Size is stored in units.

**Changes.** On a pending order: price, size, stop, target, cancel. On a trade: stop, target, trailing
distance, partial close, full close. A trade's entry price and symbol can't change, and adding to a
position is a new trade. Lines on the charts can be dragged; the result is the same change as typing it.

**Notes.** Every change offers a note. After a drag, a small note box appears and can be ignored, so
replay isn't interrupted. Closing always opens a dialog with the entry, current profit or loss, and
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
- **New trade:** symbol (follows the selected chart), direction, order type, size, stop, target; shows
  the risk in money and the risk/reward ratio
- **Open:** trades and pending orders with live profit or loss; edit or close from here
- **Closed:** past trades and the "completed trades" figures

Below the charts: step, play, speed, go to date. Selecting a trade shows its history of changes and
notes, and its lines and markers on the charts.

## 6. Plugins

A Python file or package in the plugins folder, as in fxt-journal. A plugin can add source types,
indicators and themes, and later strategies. A plugin that fails to load is reported and skipped.

## 7. Code layout

```
src/fxtreplay/
    trading/    orders, trades, fills, account          no Qt, no files, no charts
    sources/    source contract, lake, synthetic        no Qt
    plugins/    plugin API and loader                   no Qt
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
4. Limit and stop entries, trailing stops, partial closes, rewinding
5. Closed trades, stats, trade history
6. Plugins

Later: detached chart windows, backtesting, live sources, links in notes.

## 9. Decided

2026-12-26:

- A new account starts with 10,000 USD and no commission.
- Candles show mid prices by default. (MetaTrader draws bid prices; the source setting can match that.)
- One account per session, with nothing carried over between sessions.
- Open trades have their own figures, separate from the statistics of completed trades.
