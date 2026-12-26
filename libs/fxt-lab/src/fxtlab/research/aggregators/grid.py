#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.aggregators.grid`

Grid windows: every `dt` a window starts and lasts `duration`, inside the FX
trading week, summarised from raw ticks. Plain functions (usable from
notebooks), meant for collecting statistics; not a pipeline component.

FX trading week
    Sun 17:00 -> Fri 17:00 America/New_York (21:00 or 22:00 UTC, following US
    DST). DST changes on a Sunday at 02:00 NY, inside the weekend close, so a
    trading week is always exactly 5 days long. Holidays are not removed: a
    window over a holiday shows a low `tick_count` and a large `age_*`.

Grid
    Anchored at each week's open: starts at open + k*dt, kept while
    start + duration <= that week's close. No window crosses a weekend.
    A week belongs to the year of its open (UTC).

One row per window; a window is (t_start, t_end]
    week_open     datetime UTC   the week's open
    t_start       datetime UTC
    t_end         datetime UTC   t_start + duration
    open          f64?   price of the last tick at or before t_start (the quote in force)
    close         f64?   price of the last tick at or before t_end
    high, low     f64?   max / min price over ticks with t_start < t <= t_end (null if none)
    tick_count    u32    ticks with t_start < t <= t_end
    ret           f64?   ln(close / open)
    hl_range      f64?   ln(high / low)
    spread_start  f64?   ask - bid of the quote behind `open`
    spread_end    f64?   ask - bid of the quote behind `close`
    age_start     f64?   seconds from that quote to t_start (staleness)
    age_end       f64?   seconds from that quote to t_end

`price` picks the series: "mid" ((bid + ask) / 2, the default), "bid" or "ask".

Cost: one pass over the ticks for counts and quotes (binary search), plus
roughly N_ticks * duration / dt element visits for high/low (numpy reduceat).

Volatility-scaled thresholds
    `add_range_threshold` adds, per window, k times the median high - low (in
    pips) of the windows that ended in the `lookback` before it started. Pass
    the column to the move scan (`moves.scan_moves(n_pips="threshold_pips")`)
    so "a big move" means the same thing in quiet and busy years.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Literal

import numpy as np
import polars as pl

from fxtlake.schemas import TICK_TIME

if TYPE_CHECKING:
    from collections.abc import Iterable

    from fxtlake.paths import Lake

__all__ = [
    "FX_TZ", "WEEK_LENGTH", "Price",
    "add_range_threshold", "fx_week_opens", "grid_starts", "grid_windows", "lake_grid_windows", "scan_ticks",
]

FX_TZ = "America/New_York"
WEEK_OPEN_HOUR = 17                     # Sunday 17:00 NY
WEEK_LENGTH = timedelta(days=5)         # -> Friday 17:00 NY

Price = Literal["mid", "bid", "ask"]

_UTC = pl.Datetime("us", "UTC")


#!================================================================================(80)
#! the grid
#!--------------------------------------------------------------------------------(80)
def _check_spacing(duration: timedelta, dt: timedelta) -> None:
    if dt <= timedelta(0):
        raise ValueError(f"dt must be positive, got {dt}")
    if duration <= timedelta(0):
        raise ValueError(f"duration must be positive, got {duration}")
    if duration > WEEK_LENGTH:
        raise ValueError(f"duration {duration} is longer than the trading week ({WEEK_LENGTH})")


def fx_week_opens(start: date, end: date) -> pl.Series:
    """ UTC open times (Sunday 17:00 NY) of every trading week opening on a
        Sunday in [start, end]. """
    days = pl.date_range(start, end, "1d", eager=True)
    sundays = days.filter(days.dt.weekday() == 7)
    return (
        sundays.cast(pl.Datetime("us"))
        .dt.offset_by(f"{WEEK_OPEN_HOUR}h")
        .dt.replace_time_zone(FX_TZ)
        .dt.convert_time_zone("UTC")
        .rename("week_open")
    )


def grid_starts(week_opens: Iterable, duration: timedelta, dt: timedelta) -> pl.DataFrame:
    """ (week_open, t_start, t_end) for every window of the given weeks, sorted. """
    _check_spacing(duration, dt)
    n = (WEEK_LENGTH - duration) // dt + 1                      # windows per week
    opens = pl.Series("week_open", week_opens, dtype=_UTC)
    steps = pl.Series("k", np.arange(n, dtype=np.int64))
    return (
        opens.to_frame()
        .join(steps.to_frame(), how="cross")
        .with_columns((pl.col("week_open") + pl.col("k") * pl.lit(dt)).alias("t_start"))
        .with_columns((pl.col("t_start") + pl.lit(duration)).alias("t_end"))
        .select("week_open", "t_start", "t_end")
        .sort("t_start")
    )


#!================================================================================(80)
#! window stats from ticks
#!--------------------------------------------------------------------------------(80)
def _price_expr(price: Price) -> pl.Expr:
    if price == "mid":
        return (pl.col("bidPrice") + pl.col("askPrice")) / 2
    if price == "bid":
        return pl.col("bidPrice")
    if price == "ask":
        return pl.col("askPrice")
    raise ValueError(f"price must be 'mid', 'bid' or 'ask', got {price!r}")


def _to_us(s: pl.Series) -> np.ndarray:
    """ Datetime series -> int64 microseconds since epoch (UTC). """
    return s.cast(_UTC).dt.epoch("us").to_numpy()


def _range_reduce(ufunc: np.ufunc, values: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """ ufunc over values[lo[i]:hi[i]] for each i; NaN where the slice is empty.
        Slices may overlap (reduceat over interleaved bounds, keep every other). """
    out = np.full(len(lo), np.nan)
    keep = hi > lo
    if not keep.any():
        return out
    padded = np.append(values, np.nan)                          # so hi == len is a valid index
    bounds = np.empty(2 * int(keep.sum()), dtype=np.int64)
    bounds[0::2], bounds[1::2] = lo[keep], hi[keep]
    out[keep] = ufunc.reduceat(padded, bounds)[0::2]
    return out


def grid_windows(
    ticks: pl.DataFrame | pl.LazyFrame,
    windows: pl.DataFrame,
    *,
    price: Price = "mid",
) -> pl.DataFrame:
    """ Summarise `ticks` (TICK_CORE columns) over each window of `windows`
        (from `grid_starts`). See the module docstring for the columns.

        `ticks` should reach back before the first t_start (so `open` has a
        quote) and cover up to the last t_end. """
    if isinstance(ticks, pl.LazyFrame):
        ticks = ticks.collect()
    t = ticks.select(
        pl.col(TICK_TIME).cast(_UTC).alias("t"),
        _price_expr(price).alias("p"),
        (pl.col("askPrice") - pl.col("bidPrice")).alias("spread"),
    )
    if not t["t"].is_sorted():
        t = t.sort("t", maintain_order=True)

    tt = _to_us(t["t"])
    p = t["p"].to_numpy().astype(np.float64, copy=False)
    spread = t["spread"].to_numpy().astype(np.float64, copy=False)
    ws, we = _to_us(windows["t_start"]), _to_us(windows["t_end"])

    #! ticks in (start, end] are indices [i0, i1); the quote in force at x is index side='right' - 1
    i0 = np.searchsorted(tt, ws, side="right")
    i1 = np.searchsorted(tt, we, side="right")
    q0, q1 = i0 - 1, i1 - 1

    def at(values: np.ndarray, idx: np.ndarray) -> np.ndarray:
        out = np.full(len(idx), np.nan)
        ok = idx >= 0
        out[ok] = values[idx[ok]]
        return out

    def age(idx: np.ndarray, ref: np.ndarray) -> np.ndarray:
        out = np.full(len(idx), np.nan)
        ok = idx >= 0
        out[ok] = (ref[ok] - tt[idx[ok]]) / 1e6
        return out

    stats = pl.DataFrame({
        "open": at(p, q0),
        "close": at(p, q1),
        "high": _range_reduce(np.maximum, p, i0, i1),
        "low": _range_reduce(np.minimum, p, i0, i1),
        "tick_count": (i1 - i0).astype(np.uint32),
        "spread_start": at(spread, q0),
        "spread_end": at(spread, q1),
        "age_start": age(q0, ws),
        "age_end": age(q1, we),
    }, nan_to_null=True)

    return (
        pl.concat([windows.select("week_open", "t_start", "t_end"), stats], how="horizontal")
        .with_columns(
            (pl.col("close") / pl.col("open")).log().alias("ret"),
            (pl.col("high") / pl.col("low")).log().alias("hl_range"),
        )
        .select(
            "week_open", "t_start", "t_end", "open", "close", "high", "low", "tick_count",
            "ret", "hl_range", "spread_start", "spread_end", "age_start", "age_end",
        )
    )


#!================================================================================(80)
#! volatility-scaled thresholds
#!--------------------------------------------------------------------------------(80)
def add_range_threshold(
    windows: pl.DataFrame,
    *,
    pip: float,
    k: float = 1.0,
    lookback: timedelta = timedelta(days=20),
    name: str = "threshold_pips",
) -> pl.DataFrame:
    """ `windows` (one symbol, from `grid_windows`) with `name`: k * the median
        (high - low) / pip of the windows that ended in the `lookback` up to the
        last window end at or before t_start. Only windows that ended by t_start
        count, so it never looks ahead. Null for the first `lookback` of the data
        (not enough history yet). """
    if k <= 0:
        raise ValueError(f"k must be positive, got {k}")
    if lookback <= timedelta(0):
        raise ValueError(f"lookback must be positive, got {lookback}")
    size = f"{int(lookback.total_seconds() * 1_000_000)}us"
    ranges = (
        windows.select("t_end", ((pl.col("high") - pl.col("low")) / pip).alias("_rng"))
        .drop_nulls()
        .sort("t_end")
        .with_columns(pl.col("_rng").rolling_median_by("t_end", window_size=size).alias("_med"))
        .group_by("t_end", maintain_order=True).last()          # one value per end time
        .select(pl.col("t_end").alias("_t_end"), "_med")
    )
    if ranges.is_empty():
        return windows.with_columns(pl.lit(None, dtype=pl.Float64).alias(name))
    warm = ranges["_t_end"].min() + lookback
    return (
        windows.with_row_index("_i")
        .sort("t_start")
        .join_asof(ranges, left_on="t_start", right_on="_t_end", strategy="backward")
        .with_columns(
            pl.when((pl.col("t_start") >= warm) & (pl.col("_t_end") > pl.col("t_start") - lookback))
            .then(k * pl.col("_med"))
            .otherwise(None)
            .alias(name)
        )
        .sort("_i")
        .drop("_i", "_t_end", "_med")
    )


#!================================================================================(80)
#! from the lake
#!--------------------------------------------------------------------------------(80)
def scan_ticks(lake: Lake, *, symbol: str, source: str = "dukascopy", market: str = "forex") -> pl.LazyFrame:
    """ Every raw TICK file of the symbol as one lazy frame (TICK_CORE columns). """
    return lake.scan_lf("raw", keys=False, source=source, market=market, symbol=symbol, interval="TICK")


def lake_grid_windows(
    lake: Lake,
    symbol: str,
    *,
    duration: timedelta,
    dt: timedelta,
    price: Price = "mid",
    years: Iterable[int] | None = None,
    source: str = "dukascopy",
    market: str = "forex",
) -> pl.DataFrame:
    """ Grid windows for one symbol straight from lake/raw ticks, one year of
        weeks at a time (a week belongs to the year of its open). `years`
        defaults to every year with a tick file. Adds a `symbol` column. """
    _check_spacing(duration, dt)
    found = lake.raw.scan(source=source, market=market, symbol=symbol, interval="TICK")
    have = sorted({key.year for key, _ in found})
    if not have:
        raise FileNotFoundError(f"no raw TICK files for {source}/{market}/{symbol}")
    years = have if years is None else sorted(set(years))

    lf = scan_ticks(lake, symbol=symbol, source=source, market=market)
    out = []
    for y in years:
        opens = fx_week_opens(date(y, 1, 1) - timedelta(days=1), date(y, 12, 31))
        opens = opens.filter(opens.dt.year() == y)
        if opens.is_empty():
            continue
        windows = grid_starts(opens, duration, dt)
        lo = windows["t_start"].min() - timedelta(days=4)       # reach back to the previous Friday's quote
        hi = windows["t_end"].max()
        ticks = (
            lf.filter((pl.col(TICK_TIME) > pl.lit(lo).cast(pl.Datetime("ms", "UTC")))
                      & (pl.col(TICK_TIME) <= pl.lit(hi).cast(pl.Datetime("ms", "UTC"))))
            .select(TICK_TIME, "bidPrice", "askPrice")
            .collect()
        )
        out.append(grid_windows(ticks, windows, price=price))

    if not out:
        raise ValueError(f"no weeks open in years {years}")
    return pl.concat(out).with_columns(pl.lit(symbol, dtype=pl.String).alias("symbol"))
