# fxt-replay: notes for Claude

Read `SPEC.md` first and use its words. Built so far: everything up to step 10 of its section 8, except themes and strategies as plugins. `pixi run app` starts it.

```
src/fxtreplay/trading/     no Qt, no files, no charts, no other fxt- package
    model.py    prices, orders, trades, events
    markets.py  what differs per kind of thing to trade: lots, distances, margin, which currencies matter
    fills.py    what one bar does to an order or trade, without ticks (pure functions)
    engine.py   TradeEngine: commands in, events out; `advance` runs bars, `rewind` undoes
    state.py    orders, trades and balance, built only from events
    account.py  currency conversion, sizes, margin, the two groups of statistics
src/fxtreplay/sources/     where prices come from; no Qt
    base.py       the contract: Source and its roles (ChartData, TradePrices, TickData), SourceType, SourceConfig
    broker.py     WithBroker: a broker without prices and the source that has them, as one trading source
    download.py   DownloadSource: cache, progress and stopping for any source that fetches its prices
    lake.py       the fxt lake; synthetic.py: made-up prices; dukascopy.py: an example of a download plugin
    registry.py   Sources: the types, and the user's configured sources (one JSON file)
src/fxtreplay/plugins.py   Plugin, and the loader; the app's own sources go through it too. PLUGINS.md is the user's guide
src/fxtreplay/examples/    trend_band.py: what "New indicator" copies; `new_indicator` replaces its id and names
src/fxtreplay/sessions/    no Qt
    spec.py       SessionSpec: what the user chooses when creating one
    file.py       SessionFile: the `.fxr` SQLite file
    folder.py     SessionFolder: list, create, duplicate, delete
    data.py       its sources as one, cut to the session's dates, for the charts and for the engine
    replay.py     ReplaySession: file + data + ReplayFeed + TradeEngine. Screens talk to this.
src/fxtreplay/app.py       ReplayApp: what the home screen does with sources and sessions; no Qt
src/fxtreplay/qt/
    main.py       builds the window; home.py: `home` in QML, holds the open session
    session.py    SessionBridge: trades, orders and account for QML, their lines on the charts, the note box
    review.py     looking back: the list of closed trades, its statistics, one trade with its history
    download.py   runs a download in a thread and follows its progress
    library.py    offers the charts all symbols of all sources, and fetches one when a chart asks
    ticket.py     the order being prepared, with its draft lines; player.py: the clock's controls
    text.py       how prices, sizes and money are written
    qml/          Main, HomeScreen, SessionScreen and their parts
tests/test_markets.py      sizes, money and margin per market
tests/toy_plugin.py        a download plugin without a network; first-version.fxr: a SCHEMA 1 session
tests/ui.py                runs the window offscreen, with a mouse; test_window.py uses it
```

- `trading/` must work without the app: a backtest will drive it. Nothing in it may import from the rest.
- State changes only through events (`_record` then `State.apply`). Saving, undo and history rely on it.
- An event's `time` is when the session's clock knew; a fill's `at` is its time in the market. Rewinding
  uses the first, charts the second.
- Without ticks, assume the worse outcome and set `ambiguous`. Never guess silently.
- `tests/test_against_ticks.py` compares thousands of random trades with a separate tick-by-tick
  simulation. Run it for any change to the fill rules, and don't loosen it to make a change pass.
- The engine's times are UTC milliseconds; the feed, sources and `SessionSpec` use seconds. Sizes are whole units.
- Move the clock only through `session.feed`; the engine and the file follow it. Trade only inside
  `with session.trading(symbol)`, which gets the prices ready and saves.
- Symbols are ids everywhere from `sessions/` up, the engine and events included: "lake:EURUSD", with the id
  of the source's `SourceConfig`. Sources themselves only know "EURUSD". For the screen, use `symbol_name`.
- Only symbols in `session.data.tradable` reach the engine. A problem with a reference source is a warning;
  one with the trading source stops the session from opening.
- Prices are fetched only in `Source.prepare`, outside the main thread: before a session opens, or for
  symbols that join it (`ReplayApp.fetch` in the thread, then `ReplaySession.add`). `candles` and `quotes` read what is there.
- Never assume a lot size, a pip or a base currency: ask the `Instrument`, which asks its `Market`.
- Something went wrong: emit `problem`. News: `message`. Only for the list of messages: `noted`.
- Before going back, ask the user if `session.undone_by(clock)` isn't empty (`feed.previous(tf)` tells where
  `step_back` will go).
- Only traded symbols, and the pairs that convert their money, get every bar. Moving a year with three open
  trades takes about 10 s, so `Player` cuts long moves into pieces.
- Lists that change every step are given to QML as ids plus a map (`openIds`, `openTrades`), so rows and a
  button being pressed survive. Don't bind a Repeater to a list that is rebuilt every step.
- Change trades and orders through `SessionBridge._do`, so the note box appears and a refused line goes back.
- A session's screen gets its bridge once and goes before the bridge does (`HomeBridge.closeSession`).
- A change to the tables in `file.py` needs a higher `SCHEMA` and code that upgrades older files.
- 4-space indentation.
