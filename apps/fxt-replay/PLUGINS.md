# Plugins

A plugin is a Python file, or a folder with an `__init__.py`, in the plugins folder (menu **Plugins > Open
plugins folder**; files starting with `_` are ignored). Plugins run with the same rights as the app, so only
use ones you trust.

## Your own indicator

1. **Plugins > New indicator…** asks for a name, writes a working example with it, and opens the file.
2. In a session, add it from the charts' **Indicators** menu.
3. Change the file, save it, and press **F5** (**Plugins > Reload plugins**). The charts load again with
   the new version and keep their settings and drawings.

The app tries every indicator on made-up prices when it loads. If something is wrong it says what, and on
which line. If the file worked before, that version stays in use until the mistake is gone.

A small one in full, `momentum.py`:

```python
import numpy as np
from pydantic import BaseModel, Field

from fxtcharts.indicators import Indicator, Level, Plot


class Momentum(Indicator):
    id, title, short = "my-momentum", "My momentum", "Mom"
    plots = (Plot("mom", "Momentum", "$color", kind="columns", down_color="#e05c5c"),)
    levels = (Level(0),)

    class Params(BaseModel):
        length: int = Field(10, ge=1, le=500, title="Length")
        color: str = Field("#4f8cff", title="Color", json_schema_extra={"color": True})

    @staticmethod
    def compute(bars, p):
        out = np.full(len(bars), np.nan)
        out[p.length:] = bars.close[p.length:] - bars.close[:-p.length]
        return {"mom": out}
```

| part | meaning |
|---|---|
| `id` | Unique, and best left alone: saved charts refer to it. |
| `title`, `short` | The name in the Indicators menu, and on the chart. |
| `overlay` | `True` draws over the candles; `False` (the default) in a pane below. |
| `plots` | What is drawn. Kinds: `line`, `step`, `area`, `circles`, `histogram`, `columns`. `down_color` colors columns and histograms below zero. |
| `fills`, `levels` | A color between two plots, and fixed horizontal lines. |
| `Params` | The settings: whole numbers, decimals, booleans, choices (`Literal["a", "b"]`) and colors. |
| `warmup(p)` | How many earlier bars to read, so the first visible values are right. 500 if left out. |
| `compute(bars, p)` | One array per plot, one value per bar, `NaN` for a gap. |

- `bars` has numpy arrays: `time` (when the bar opens, UTC seconds), `open`, `high`, `low`, `close`, `volume`.
- `fxtcharts.indicators.math` has `sma`, `ema`, `rma`, `stdev`, `highest`, `lowest`, `true_range` and `source`.
- **A value may only use its own bar and earlier ones.** Anything else would show the future in a replay. The
  app refuses indicators where it notices this, such as a pivot drawn on the bar where it happened: draw it on
  the bar that confirmed it. The check uses the default settings and made-up prices, so it can miss some.
- The first bar in `bars` is only the first one that was read. A running total should start at something fixed,
  such as the beginning of a day.
- The last bar may still be forming, and its value changes with it.
- An indicator sees the bars of its own chart, not another timeframe or symbol.
- Packages the app doesn't have need to be added to its environment (`pixi add` in `apps/fxt-replay`).

The app's own indicators are good examples: `libs/fxt-charts/src/fxtcharts/indicators/library.py`.

## Sources, and several things in one plugin

A file with only indicators needs nothing else. To add a source of prices, or both, end the file with a plugin:

```python
from fxtreplay.plugins import Plugin


class MyPlugin(Plugin):
    id = "my-plugin"
    name = "My plugin"

    def source_types(self):
        return [MySourceType()]

    def indicators(self):
        return [Momentum]


plugin = MyPlugin()
```

A source type can also set `origin = "local"` or `origin = "web"`. The app shows it behind the source's name,
like "dukascopy-python (web)".

`src/fxtreplay/sources/base.py` has the contract for a source, and `sources/dukascopy.py` is an example that
downloads. What a source can do is up to the methods it has: `candles` puts its symbols on charts, `quotes`
lets the ones marked `tradable` be traded, and `ticks` makes fills exact. Leave out what it can't do.

A symbol marked `tradable` also needs its `base` and `quote` ("XAU" and "USD"), and `market="metals"` if it isn't
a currency pair. `lot` and `leverage` are for a broker whose terms differ from the usual ones. A source that has
tradable symbols but no `quotes` is a broker without prices: the new session form then asks which source to take
the prices from. Symbols are matched by their base and quote.

After a reload, sources that are already open go on as they were until the app is restarted.
