# fxt-charts: notes for Claude

Chart workspace library. Depends on `fxt-shell` (path dependency). See README.md for the design.

```
src/fxtcharts/
    core/         bars, timeframes, sources, Feed + ReplayFeed   (no Qt)
    indicators/   base contract, math, bundled indicators        (no Qt)
    marks.py      Line, Marker: what an app puts on the charts   (no Qt)
    layout.py     StartLayout: the first opening of a workspace  (no Qt)
    service.py    ChartService: every request the page may make  (no Qt)
    qt/           ChartModel, and the FxtCharts QML module
    assets/web/   the page: host, app, indicators, marks; vendor/ is built from web/, don't edit
    demo/         example app: synthetic data, playback, draggable lines
web/              bundles Vela; needs Node, only to change its version or exports
tests/driver.py   runs the demo and evaluates JavaScript in its page
```

- Keep out: trades, orders, sessions, playback, data sources. If the library seems to need one, add
  something general instead (as lines did). Those things live in the app or in `demo/`.
- The page's own names for symbols (`made_up:EURUSD`, sometimes without a source) stay in the page:
  `host.idOf` turns them into Python's ids. Never cut a prefix off by hand.
- In the page, `byId` has every symbol on offer and `here` the ones the feed has. Ask Python for bars only
  after `want(symbol)`. Source names are shown by CSS (`showLabels`); as Vela's `prefix` they would become part of ids.
- No lookahead: bars reach the page only through a `Feed`, which stops at its cursor. Keep
  `test_no_lookahead` and `test_only_uses_the_past` passing for anything new.
- Indicator updates send only changed bars and are merged in the page, so `compute()` must not
  change earlier values.
- `marks.js` registers its window mouse handlers before Vela's; keep `createMarks` ahead of `open()`.
- Keep the filter for repeated mouse moves in `app.js` ahead of every other mouse handler. Without it a
  resting mouse makes the page redraw forever (`tests/test_mouse.py`).
- Vela's docs ship in `web/node_modules/@luxalgo/vela/docs` after `npm install`.
- Vela saves every color with a layout. `rethemed` in `app.js` gives a layout the current theme's colors when it
  opens, except those the user picked; a color that `chartTheme` starts to set belongs in `THEMED` too.
- Timeframe keys are Vela's: minutes as "1".."240", then "1D", "1W", "1M" (a month; "1" is a minute).
- 4-space indentation everywhere (Python, QML, JS).
