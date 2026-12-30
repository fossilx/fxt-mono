"""An indicator of your own. Change it, save it, and choose Plugins > Reload plugins (F5) to see the result."""

import numpy as np
from pydantic import BaseModel, Field

from fxtcharts.indicators import Fill, Indicator, Plot
from fxtcharts.indicators.math import ema


class MyIndicator(Indicator):
    # A unique id (saved charts refer to it), the name in the Indicators menu, and the one on the chart.
    id, title, short = "trend-band", "Trend band", "Band"
    overlay = True                               # over the candles; False gives it its own pane below

    # What is drawn. "$fast_color" is the setting with that name.
    plots = (
        Plot("fast", "Fast", "$fast_color", width=2),
        Plot("slow", "Slow", "$slow_color", width=2),
        Plot("cross", "Cross", "$fast_color", kind="circles", width=4),
    )
    fills = (Fill("fast", "slow", "$fast_color", opacity=0.12),)

    # The settings, with their defaults. The chart makes the dialog for them.
    class Params(BaseModel):
        fast: int = Field(20, ge=1, le=1000, title="Fast length")
        slow: int = Field(50, ge=1, le=1000, title="Slow length")
        fast_color: str = Field("#4f8cff", title="Fast color", json_schema_extra={"color": True})
        slow_color: str = Field("#f0b429", title="Slow color", json_schema_extra={"color": True})

    @staticmethod
    def warmup(p):
        """How many bars to read before the first one on the chart, so that its value is right."""
        return 12 * max(p.fast, p.slow)

    @staticmethod
    def compute(bars, p):
        """`bars` has the arrays time, open, high, low, close and volume. Return one array for each plot, as long
        as those, with NaN where there is nothing to draw. A value may only use its own bar and earlier ones."""
        fast, slow = ema(bars.close, p.fast), ema(bars.close, p.slow)
        above = fast > slow
        ready = ~np.isnan(fast) & ~np.isnan(slow)
        cross = np.full(len(bars), np.nan)
        changed = np.flatnonzero((above[1:] != above[:-1]) & ready[:-1]) + 1
        cross[changed] = slow[changed]
        return {"fast": fast, "slow": slow, "cross": cross}
