#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.testing`: synthetic bid/ask minute bars

    m  = minute_bars(times, close=prices, spread=0.02)   # hand-built paths for exact tests
    m  = random_walk_minutes(2021, 2022, seed=0)          # a driftless market, weekdays only
    md = MarketData.from_frames("EURJPY", m)              # hourly bars + ATR derived from it

Prices are mid; bid/ask = mid -/+ spread / 2 on every OHLC field.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import numpy as np
import polars as pl

__all__ = ["minute_bars", "random_walk_minutes"]


def minute_bars(
    time: pl.Series | Sequence[datetime],
    close: Sequence[float] | np.ndarray,
    *,
    open: Sequence[float] | np.ndarray | None = None,
    high: Sequence[float] | np.ndarray | None = None,
    low: Sequence[float] | np.ndarray | None = None,
    spread: float | Sequence[float] | np.ndarray = 0.02,
    first_open: float | None = None,
) -> pl.DataFrame:
    """ Bid/ask minute bars from a mid path. open defaults to the previous close
        (first_open, or close[0], for the first bar); high/low default to max/min(open, close). """
    t = time if isinstance(time, pl.Series) else pl.Series("time", list(time))
    t = t.alias("time").cast(pl.Datetime("us", "UTC"))
    c = np.asarray(close, dtype=float)
    o = np.asarray(open, dtype=float) if open is not None else np.r_[c[0] if first_open is None else first_open, c[:-1]]
    h = np.asarray(high, dtype=float) if high is not None else np.maximum(o, c)
    lo = np.asarray(low, dtype=float) if low is not None else np.minimum(o, c)
    hs = np.broadcast_to(np.asarray(spread, dtype=float), c.shape) / 2
    cols = {"time": t}
    for side, sgn in (("bid", -1.0), ("ask", 1.0)):
        for name, v in (("open", o), ("high", h), ("low", lo), ("close", c)):
            cols[f"{side}_{name}"] = v + sgn * hs
    return pl.DataFrame(cols)


def random_walk_minutes(first_year: int, last_year: int, *, seed: int = 0, start: float = 150.0,
                        vol: float = 0.006, spread: float = 0.015, drift: float = 0.0) -> pl.DataFrame:
    """ Weekday minute bars (Sunday 22:00 to Friday 21:00 UTC) of a random walk with a busier
        07-17 UTC session. `vol` and `drift` are per minute, in price units. """
    t0, t1 = datetime(first_year, 1, 1, tzinfo=UTC), datetime(last_year + 1, 1, 1, tzinfo=UTC)
    t = pl.datetime_range(t0, t1, "1m", closed="left", time_unit="us", time_zone="UTC", eager=True)
    wd, hr = t.dt.weekday(), t.dt.hour()
    keep = (wd <= 4) | ((wd == 5) & (hr < 21)) | ((wd == 7) & (hr >= 22))
    t = t.filter(keep)
    hour = t.dt.hour().to_numpy()
    rng = np.random.default_rng(seed)
    sig = np.where((hour >= 7) & (hour < 17), vol * 1.5, vol * 0.7)
    r = drift + rng.normal(0.0, 1.0, len(t)) * sig
    c = start + np.cumsum(r)
    o = np.r_[start, c[:-1]]
    wick = np.abs(rng.normal(0, 0.5, len(t))) * sig
    return minute_bars(t, c, open=o, high=np.maximum(o, c) + wick, low=np.minimum(o, c) - wick, spread=spread)
