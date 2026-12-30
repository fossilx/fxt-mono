# fxt-charts

A TradingView-style chart workspace as a QML component: a grid of charts on any symbol and
timeframe, indicators calculated in Python, drawings, and lines the user can drag. The app brings
the data and decides what lines mean; this library knows nothing about trades or sessions.

```bash
pixi install
pixi run demo       # made-up data, a replay bar and lines to drag
pixi run test
```

## Using it in an app

Built on `fxt-shell`. In Python:

```python
from fxtcharts import ChartModel, ChartSpec, Line, ReplayFeed, StartLayout
from fxtcharts.qt import QML_DIR

shell = ShellApp(info, content=..., web_engine=True, qml_paths=[QML_DIR])
feed = ReplayFeed(source, cursor)
charts = ChartModel(feed, layout=saved_string, start=StartLayout(1, 2, (ChartSpec("EURUSD", "60"),)))
charts.layoutChanged.connect(save_string)       # layout, indicators and drawings, as one string
shell.expose("charts", charts)
```

In QML:

```qml
import FxtCharts

ChartWorkspace { model: charts; onMessage: (text, level) => win.toast(text, level) }
```

Moving the feed's clock (`feed.step("15")`, `feed.advance(t)`, `feed.seek(t)`) updates every chart
that follows it. `charts.busy` is true until the page has drawn the last move, so playback can wait.

### Symbols the feed doesn't have yet

```python
charts.offer(instruments)                       # the symbol search lists these too
charts.wanted.connect(fetch)                    # a chart asks for one, by its id: take your time
charts.supply("yahoo:^SPX")                     # after source.instruments() has it and feed.refresh()
charts.supply("yahoo:^SPX", "No network")       # or: it can't be had
```

The chart shows that it is loading until the answer comes; everything else goes on. `Instrument.source_name` is
what the search shows as the symbol's source.

### Enlarging a chart

**Ctrl+Enter** gives the selected chart the whole grid, and brings the grid back. The mouse does the
same: move it near the bottom of a chart and click **Maximize chart**. The other charts keep
following the clock, and going back in time keeps the chart enlarged. It isn't saved in the layout.
(The button at a chart's top right enlarges one pane inside that chart, such as its RSI.)

### Keyboard shortcuts

**?** on a chart lists every shortcut, including the ones your app adds:

```python
charts.add_shortcut("shift+arrowright", "Forward one step", player.stepForward, "Replay")   # before the view loads
```

To open the same list from a menu, call `showShortcuts()` on the `ChartWorkspace`:

```qml
Action { text: "&Keyboard shortcuts"; onTriggered: workspace.showShortcuts() }
```

Shortcuts the app defines in QML (`Action { shortcut: … }`) aren't in the list; its menus show those.
The charts use Alt with H, L, P, R, T and V, so don't give a top-level menu one of those letters (`&Help`).

### Lines

```python
charts.set_lines("trade-12", "EURUSD", [
    Line("entry", 1.0850, "Long"),
    Line("stop", 1.0820, "Stop -30.0 pips", "@negative", "dashed", draggable=True),
])
charts.lineMoved.connect(on_moved)              # group, line id, price
charts.clear_lines("trade-12")
```

- A group shows on every chart of its symbol (its id, `"lake:EURUSD"`, if it has a source). Setting it again replaces it.
- `lineDragged` fires while the mouse moves, so the app can update the text. `lineMoved` fires once,
  when the user lets go.
- **The app has the last word.** After `lineMoved` the chart shows whatever price the app has set, so
  a refused move goes back by itself.
- A line outside the visible prices keeps its label at that edge, with an arrow. The label can be dragged.
- `start` and `end` (UTC seconds) limit a line to a stretch of time, and `label=False` leaves its label out.
- Lines aren't drawings: the user can't delete, undo or restyle them, and they aren't saved in the layout.
- Colors are `#rrggbb` or `@name` for a theme color. `Marker` puts a small mark at a time and price.

`charts.show_range(symbol, start, end)` scrolls the charts of a symbol to a stretch of time, loading older bars
if needed. `rangeShown` then says "", or why no chart could: "symbol" (none shows it) or "far" (too many bars
since then). `charts.show_latest()` takes them back.

The demo's `ideas.py` is a complete example.

## How it fits together

```
your app                    this library
BarSource ──> ReplayFeed ──> ChartModel ──> host.js ──> app.js         Vela workspace
              (or any Feed)  ChartService               indicators.js  draws Python's values
                                                        marks.js       lines and markers
```

- `ReplayFeed` builds each chart's newest bar from the base bars seen so far, so nothing later than
  its cursor can reach a chart. An instrument's `resolution` sets its lowest timeframe, and a bar
  shows when it is over: daily bars from outside appear a day after their time.
- An instrument with a `source` is called `"lake:EURUSD"` everywhere (`Instrument.id`), so a feed can mix
  sources that have the same symbols. The first instrument sets the clock. Layouts saved without sources
  still open: their symbols go to the first source that has them.
- Going forward sends only changed bars. `seek` reloads the charts.
- A live feed would be another class with the `Feed` protocol (`core/feed.py`).
- One `ChartModel` per view. Several can follow the same feed.
- `ChartService` has no Qt, and `host.js` is the page's only link to Python.

## Adding an indicator

Add a class to `src/fxtcharts/indicators/library.py`, or in an app, call `register` on your own. The
menu, settings dialog and saved layouts follow from it.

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

A value may only use its own bar and earlier ones; the tests check that for every bundled indicator.

For indicators that an app's users write, `check` tries one out and raises an `IndicatorError` that says what
is wrong, `set_added` replaces all that were added before, and `ChartModel.restart()` loads the page again
with its layout.

## Known limits

- Daily and weekly bars carry the time they open (17:00 New York, as in fxt-journal), so Monday's bar
  is labelled Sunday. Monthly bars are calendar months and carry the first day of theirs.
- A chart loads 3,000 bars at a time when it is scrolled back, and at most 20,000 (`PAGE` and `MOST` in `app.js`).
- `ReplayFeed` holds a symbol's whole base history in memory.
- On Heikin Ashi charts, Python indicators still use the real candles.

## The chart library

[Vela](https://velacharts.dev) by LuxAlgo, Apache 2.0, bundled as `assets/web/vendor/vela.js`. Its
license asks for a visible credit: keep the small logo on the chart. The version is pinned because
Vela is new and changes often. To update it, change the version in `web/package.json`, run
`npm install && npm run build` in `web/`, then `pixi run test`.
