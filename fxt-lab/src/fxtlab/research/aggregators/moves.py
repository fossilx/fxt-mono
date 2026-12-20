#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.aggregators.moves`

Buy-side move scan: walk grid windows (see `grid`) in time order; when a
window's pip return (close - open) is above `n_pips`, follow the ticks from
its start until the move is over, record it, and carry on scanning from the
first window that starts at or after the move's end. Moves never overlap.

For one triggering window (start_time = its t_start, start_price = its open):
    level        start_price + n_pips * pip
    cross_time   first tick after start_time with price >= level (the move is confirmed)
    end_time     first tick after cross_time more than r_pips below the running peak
                 (peak = highest price since cross_time); r_pips defaults to n_pips
The window's close is above the level, so a crossing always exists inside it.
Ending on a pullback from the peak (zigzag / "directional change") lets a move
ride out small dips while it keeps making new highs.

One row per move
    window_start, window_end   datetime UTC   the triggering window
    start_time, start_price    the window's t_start and open
    level                      f64
    r_pips                     f64            the pullback that ends a move
    cross_time, cross_price    the confirming tick
    end_time?, end_price?      the tick that pulled back more than r_pips (null unless status = "ended")
    peak_time, peak_price      highest price from cross_time up to (not including) end_time
    peak_pips                  (peak_price - start_price) / pip
    tick_count                 ticks from cross_time up to (not including) end_time
    status                     "ended" | "timeout" (max_duration passed) | "open" (ran out of ticks)

Notes
- Detection looks at the whole window (its close), so start_time isn't a time
  you could have acted at: this is for statistics on moves, not entries.
- A move keeps going across weekends and year ends while the price stays above
  the level; without `max_duration` a strong trend can make one move last months.
- After a "timeout" the scan resumes at start_time + max_duration; after an
  "open" move it stops.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import timedelta
from functools import lru_cache
from typing import TYPE_CHECKING

import numpy as np
import polars as pl

from fxtlake.schemas import TICK_TIME

from .grid import Price, _price_expr

if TYPE_CHECKING:
    from fxtlake.paths import Lake

__all__ = ["TickArrays", "buy_moves", "lake_buy_moves", "lake_ticks", "pip_size"]

_UTC = pl.Datetime("us", "UTC")
_FIRST_CHUNK = 4_096
_MAX_CHUNK = 1 << 20


def pip_size(symbol: str) -> float:
    """ Forex pip: 0.01 for JPY-quoted pairs, else 0.0001. """
    return 0.01 if symbol.upper().endswith("JPY") else 0.0001


#!================================================================================(80)
#! tick sources
#!--------------------------------------------------------------------------------(80)
class TickArrays:
    """ Sorted tick times (int64 us UTC) and prices, served forward from a time.
        `blocks(after_us)` yields consecutive (t, p) blocks, in order, starting
        with the one that holds after_us (earlier blocks may be skipped). """

    def __init__(self, blocks: Callable[[int], Iterator[tuple[np.ndarray, np.ndarray]]]):
        self._blocks = blocks

    @classmethod
    def from_frame(cls, ticks: pl.DataFrame | pl.LazyFrame, price: Price = "mid") -> TickArrays:
        t, p = _arrays(ticks, price)

        def blocks(_after_us: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
            yield t, p
        return cls(blocks)

    def chunks(self, after_us: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
        """ (t, p) chunks of every tick with t > after_us, in order; chunks grow
            so short searches stay cheap. """
        size = _FIRST_CHUNK
        for t, p in self._blocks(after_us):
            i = int(np.searchsorted(t, after_us, side="right"))
            while i < len(t):
                j = min(i + size, len(t))
                yield t[i:j], p[i:j]
                i, size = j, min(size * 2, _MAX_CHUNK)


def _arrays(ticks: pl.DataFrame | pl.LazyFrame, price: Price) -> tuple[np.ndarray, np.ndarray]:
    df = ticks.lazy().select(pl.col(TICK_TIME).cast(_UTC).alias("t"), _price_expr(price).alias("p")).collect()
    if not df["t"].is_sorted():
        df = df.sort("t", maintain_order=True)
    return df["t"].dt.epoch("us").to_numpy(), df["p"].to_numpy().astype(np.float64, copy=False)


#!================================================================================(80)
#! one move
#!--------------------------------------------------------------------------------(80)
def _follow(ticks: TickArrays, start_us: int, level: float, pullback: float, limit_us: int | None) -> dict:
    """ Scan forward from start_us: find the crossing of `level`, then the first tick more
        than `pullback` (price units) below the running peak. """
    out: dict = {"cross_us": None, "cross_price": None, "end_us": None, "end_price": None,
                 "peak_us": None, "peak_price": None, "tick_count": 0, "status": "open"}
    crossed = False
    for t, p in ticks.chunks(start_us):
        timed_out = False
        if limit_us is not None:                                # drop ticks past the time limit
            cut = int(np.searchsorted(t, limit_us, side="right"))
            if cut < len(t):
                t, p, timed_out = t[:cut], p[:cut], True
        i = 0
        if not crossed:
            hit = np.flatnonzero(p >= level)
            if not len(hit):
                if timed_out:
                    out["status"] = "timeout"
                    return out
                continue
            i, crossed = int(hit[0]), True
            out["cross_us"], out["cross_price"] = int(t[i]), float(p[i])
            out["peak_us"], out["peak_price"] = int(t[i]), float(p[i])
        seg = p[i:]
        run_peak = np.maximum.accumulate(np.maximum(seg, out["peak_price"]))   # carries the peak across chunks
        below = np.flatnonzero(seg < run_peak - pullback)
        stop = i + int(below[0]) if len(below) else len(p)
        if stop > i:
            k = i + int(np.argmax(p[i:stop]))
            if p[k] > out["peak_price"]:
                out["peak_us"], out["peak_price"] = int(t[k]), float(p[k])
            out["tick_count"] += stop - i
        if len(below):
            out["end_us"], out["end_price"], out["status"] = int(t[stop]), float(p[stop]), "ended"
            return out
        if timed_out:
            out["status"] = "timeout"
            return out
    return out


#!================================================================================(80)
#! the scan
#!--------------------------------------------------------------------------------(80)
def buy_moves(
    windows: pl.DataFrame,
    ticks: TickArrays | pl.DataFrame | pl.LazyFrame,
    *,
    n_pips: float,
    pip: float,
    r_pips: float | None = None,
    price: Price = "mid",
    max_duration: timedelta | None = None,
) -> pl.DataFrame:
    """ Buy-side moves (see the module docstring). `windows` needs t_start,
        t_end, open, close (from `grid_windows`, same `price`). `r_pips`
        (default: `n_pips`) is the pullback from the peak that ends a move. """
    if n_pips <= 0:
        raise ValueError(f"n_pips must be positive, got {n_pips}")
    r_pips = n_pips if r_pips is None else r_pips
    if r_pips <= 0:
        raise ValueError(f"r_pips must be positive, got {r_pips}")
    if not isinstance(ticks, TickArrays):
        ticks = TickArrays.from_frame(ticks, price)

    cand = (
        windows.filter(((pl.col("close") - pl.col("open")) / pip) > n_pips)
        .sort("t_start")
        .select("t_start", "t_end", "open")
    )
    starts = cand["t_start"].dt.epoch("us").to_numpy()
    ends = cand["t_end"].dt.epoch("us").to_numpy()
    opens = cand["open"].to_numpy()
    limit = None if max_duration is None else int(max_duration / timedelta(microseconds=1))

    rows, i = [], 0
    while i < len(starts):
        s, level = int(starts[i]), float(opens[i]) + n_pips * pip
        m = _follow(ticks, s, level, r_pips * pip, None if limit is None else s + limit)
        rows.append({"window_start": s, "window_end": int(ends[i]), "start_time": s,
                     "start_price": float(opens[i]), "level": level, "r_pips": float(r_pips), **m})
        if m["status"] == "ended":
            resume = m["end_us"]
        elif m["status"] == "timeout":
            resume = s + limit
        else:
            break
        i = int(np.searchsorted(starts, resume, side="left"))

    return _frame(rows, pip)


def _frame(rows: list[dict], pip: float) -> pl.DataFrame:
    us = pl.Int64
    schema = {"window_start": us, "window_end": us, "start_time": us, "start_price": pl.Float64,
              "level": pl.Float64, "r_pips": pl.Float64, "cross_us": us, "cross_price": pl.Float64, "end_us": us,
              "end_price": pl.Float64, "peak_us": us, "peak_price": pl.Float64,
              "tick_count": pl.UInt32, "status": pl.String}
    df = pl.DataFrame(rows, schema=schema)
    to_dt = lambda c: pl.from_epoch(pl.col(c), time_unit="us").dt.replace_time_zone("UTC")
    return df.select(
        to_dt("window_start").alias("window_start"),
        to_dt("window_end").alias("window_end"),
        to_dt("start_time").alias("start_time"),
        "start_price",
        "level",
        "r_pips",
        to_dt("cross_us").alias("cross_time"),
        "cross_price",
        to_dt("end_us").alias("end_time"),
        "end_price",
        to_dt("peak_us").alias("peak_time"),
        "peak_price",
        ((pl.col("peak_price") - pl.col("start_price")) / pip).alias("peak_pips"),
        "tick_count",
        "status",
    )


#!================================================================================(80)
#! from the lake
#!--------------------------------------------------------------------------------(80)
def lake_ticks(
    lake: Lake, symbol: str, *, price: Price = "mid", source: str = "dukascopy", market: str = "forex",
    keep_years: int = 2,
) -> TickArrays:
    """ Lake ticks loaded one yearly file at a time, on demand (the last
        `keep_years` loaded stay in memory). """
    found = sorted(lake.raw.scan(source=source, market=market, symbol=symbol, interval="TICK"),
                   key=lambda kp: kp[0].year)
    if not found:
        raise FileNotFoundError(f"no raw TICK files for {source}/{market}/{symbol}")
    years = [k.year for k, _ in found]
    paths = {k.year: p for k, p in found}

    @lru_cache(maxsize=keep_years)
    def load(year: int) -> tuple[np.ndarray, np.ndarray]:
        return _arrays(pl.scan_parquet(paths[year], hive_partitioning=False), price)

    def blocks(after_us: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
        y0 = int(np.datetime64(after_us, "us").astype("datetime64[Y]").astype(int)) + 1970
        for y in years:
            if y >= y0:
                yield load(y)
    return TickArrays(blocks)


def lake_buy_moves(
    lake: Lake,
    symbol: str,
    windows: pl.DataFrame,
    *,
    n_pips: float,
    r_pips: float | None = None,
    price: Price = "mid",
    max_duration: timedelta | None = None,
    source: str = "dukascopy",
    market: str = "forex",
) -> pl.DataFrame:
    """ `buy_moves` for one symbol, reading lake/raw ticks as the scan needs them.
        Adds `symbol`. """
    ticks = lake_ticks(lake, symbol, price=price, source=source, market=market)
    moves = buy_moves(windows, ticks, n_pips=n_pips, pip=pip_size(symbol), r_pips=r_pips, price=price,
                      max_duration=max_duration)
    return moves.with_columns(pl.lit(symbol, dtype=pl.String).alias("symbol"))

