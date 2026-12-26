# fxt-charts

A test bed for a TradingView-style chart workspace: tiled charts on any symbol and timeframe, each
with its own indicators and drawings, all following one replay clock. Synthetic data for now.

```bash
pixi install
pixi run app
pixi run test
```

Needs `../../libs/fxt-shell` (the window, themes and settings).

## Using it

- **Layout**: the grid button picks 1 to 16 charts; drag the dividers to resize.
- **Symbol / timeframe**: click a chart, then type a letter for a symbol or a digit for a timeframe.
- **Indicators**: click a chart, then **Indicators** in the top bar (or press `/`), and pick one. Names ending in **(Python)** are calculated here. The rest are Vela's own. Add the
  same one as often as you like. Hover over its name on the chart to hide it, change its settings or
  remove it.
- **Replay**: the bar at the bottom, or Shift+Right (forward), Shift+Left (back), Shift+Down (play).
  A 4H candle forms a little with every 15-minute step, as it would live.
- Press `?` on a chart for all shortcuts.

The layout, indicators, drawings and replay position are saved when you close it
(`~/.local/share/fxt-charts/` on Linux; delete `workspace.json` to start over).

## How it fits together

```
Python                                         JavaScript, one web view
ReplayFeed ──> ChartService ──> ChartsBridge ──> host.js ──> app.js (Vela workspace)
(bars, clock)  (JSON answers)   (Qt, playback)              indicators.js (draws Python's values)
```

- The page never sees anything past the clock: `ReplayFeed` builds each chart's newest bar from the
  minutes seen so far.
- Going forward, only changed bars are sent. Going back, or jumping to a date, reloads the charts.
- `ChartService` has no Qt, and `host.js` is the page's only link to it. A browser or phone version
  would replace those two ends with a websocket.

## Adding an indicator

Add a class to `src/fxtcharts/indicators/library.py`. The menu, settings dialog and saved layouts
follow from it.

```python
@register
class Momentum(Indicator):
    id, title, short = "momentum", "Momentum", "Mom"      # overlay = True draws over the candles
    plots = (Plot("mom", "Momentum", "$color", width=2),)
    levels = (Level(0),)

    class Params(BaseModel):
        length: int = Field(10, ge=1, le=500)
        color: str = Field("#4f8cff", json_schema_extra={"color": True})

    @staticmethod
    def compute(bars, p):
        out = np.full(len(bars), np.nan)
        out[p.length:] = bars.close[p.length:] - bars.close[:-p.length]
        return {"mom": out}
```

A value may only use its own bar and earlier ones; the tests check that for every registered indicator.

## Using real data

Write a class with `name`, `instruments()` and `minutes(symbol)` (see `core/source.py`) and pass it to
`build(source=...)` in `qt/app.py`. It must return a symbol's whole 1-minute history; loading in parts
would come next for very long ones.

## Known limits

- Daily and weekly bars carry the time they open (17:00 New York, as in fxt-journal), so Monday's bar
  is labelled Sunday.
- One price per bar: no bid and ask, and no orders yet.
- On Heikin Ashi charts, Python indicators still use the real candles.

## The chart library

[Vela](https://velacharts.dev) by LuxAlgo, Apache 2.0, bundled as `assets/web/vendor/vela.js`. Its
license asks for a visible credit: keep the small logo on the chart. The version is pinned because
Vela is new and changes often. To update it, change the version in `web/package.json`, run
`npm install && npm run build` in `web/`, then `pixi run test`.
