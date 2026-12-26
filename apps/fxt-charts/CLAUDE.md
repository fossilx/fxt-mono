# fxt-charts: notes for Claude

Chart workspace test bed. Depends on `fxt-shell` (path dependency). See README.md for the design.

```
src/fxtcharts/
    core/         bars, timeframes, sources, ReplayFeed      (no Qt)
    indicators/   base contract, math, bundled indicators    (no Qt)
    service.py    ChartService: every request a page may make (no Qt)
    qt/           app, bridge (playback), Charts.qml, ReplayBar.qml
    assets/web/   the page: host.js, indicators.js, app.js, vendor/ (built from web/, don't edit)
web/              bundles Vela; needs Node, only to change its version
tests/driver.py   runs the real app and evaluates JavaScript in its page
```

- No lookahead: bars reach the page only through `ReplayFeed`, which cuts at the cursor. Keep
  `test_no_lookahead` and `test_only_uses_the_past` passing for anything new.
- Indicator updates send only changed bars and are merged in the page, so `compute()` must not
  change earlier values.
- Vela's docs ship in `web/node_modules/@luxalgo/vela/docs` after `npm install`.
- Timeframe keys are Vela's: minutes as "1".."240", then "1D", "1W".
- 4-space indentation everywhere (Python, QML, JS).
