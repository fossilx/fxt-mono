#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.aggregators.moves`

Move scan, buy or sell side: walk grid windows (see `grid`) in time order; when
a window's pip return (close - open) is beyond `n_pips` in the side's
direction (above for buy, below for sell), follow the ticks from its start
until the move is over, record it, and carry on scanning from the first window
that starts at or after the move's end. Moves of one side never overlap; buy
and sell moves are scanned separately, so a buy move and a sell move can.

Everything below is written for the buy side. A sell move is the same scan on
the price turned upside down: "above" becomes "below", the peak is the lowest
price and the trough the highest.

For one triggering window (start_time = its t_start, start_price = its open):
    level        start_price + n_pips * pip
    trough_time  lowest price from start_time up to the crossing (start_price if
                 nothing went lower): where the move really began
    cross_time   first tick after start_time with price >= level (the move is confirmed)
    end_time     first tick after cross_time more than r_pips below the running peak
                 (peak = highest price since cross_time); r_pips defaults to n_pips
The window's close is above the level, so a crossing always exists inside it.
Ending on a pullback from the peak (zigzag / "directional change") lets a move
ride out small dips while it keeps making new highs.

Thresholds
    `n_pips` and `r_pips` are numbers, or the name of a column of `windows`
    holding one threshold per window (e.g. from `grid.add_range_threshold`,
    which scales them to recent volatility). Windows with a null threshold are
    skipped.

One row per move
    window_start, window_end   datetime UTC   the triggering window
    side                       str            "buy" | "sell"
    start_time, start_price    the window's t_start and open
    n_pips                     f64            the threshold used for this move
    level                      f64
    r_pips                     f64            the pullback that ends a move
    trough_time, trough_price  where the move began (see above)
    cross_time, cross_price    the confirming tick
    end_time?, end_price?      the tick that pulled back more than r_pips (null unless status = "ended")
    peak_time, peak_price      best price from cross_time up to (not including) end_time
    peak_pips                  start_price -> peak_price, in pips, positive in the side's direction
    move_pips                  trough_price -> peak_price, in pips, positive in the side's direction
    tick_count                 ticks from cross_time up to (not including) end_time
    status                     "ended" | "timeout" (max_duration passed) | "open" (ran out of ticks)

Notes
- Detection looks at the whole window (its close), so neither start_time nor
  trough_time is a time you could have acted at: this is for statistics on
  moves and for labels (see `label_windows`), not entries.
- A move keeps going across weekends and year ends while the price stays beyond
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
from typing import TYPE_CHECKING, Literal

import numpy as np
import polars as pl

from fxtlake.schemas import TICK_TIME

from .grid import Price, _price_expr

if TYPE_CHECKING:
    from fxtlake.paths import Lake

__all__ = [
    "Side", "TickArrays", "buy_moves", "label_windows", "lake_buy_moves", "lake_moves", "lake_ticks",
    "pip_size", "scan_moves", "sell_moves",
]

Side = Literal["buy", "sell"]
_SIGN = {"buy": 1.0, "sell": -1.0}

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
def _follow(ticks: TickArrays, start_us: int, start_price: float, level: float, pullback: float,
            limit_us: int | None, sign: float = 1.0) -> dict:
    """ Scan forward from start_us: track the trough until the crossing of `level`, then
        find the first tick more than `pullback` (price units) behind the running peak.
        Works on q = sign * price, so "higher" is always the side's direction. """
    lvl = sign * level
    trough_us, trough_q = start_us, sign * start_price
    peak_us, peak_q = None, None
    out: dict = {"cross_us": None, "cross_price": None, "end_us": None, "end_price": None,
                 "tick_count": 0, "status": "open"}

    def done(status: str) -> dict:
        out["status"] = status
        out["trough_us"], out["trough_price"] = trough_us, sign * trough_q
        out["peak_us"] = peak_us
        out["peak_price"] = None if peak_q is None else sign * peak_q
        return out

    for t, p in ticks.chunks(start_us):
        timed_out = False
        if limit_us is not None:                                # drop ticks past the time limit
            cut = int(np.searchsorted(t, limit_us, side="right"))
            if cut < len(t):
                t, p, timed_out = t[:cut], p[:cut], True
        q = p if sign > 0 else -p
        i = 0
        if peak_q is None:                                      # not crossed yet
            hit = np.flatnonzero(q >= lvl)
            upto = int(hit[0]) if len(hit) else len(q)
            if upto:                                            # the trough, before the crossing
                k = int(np.argmin(q[:upto]))
                if q[k] < trough_q:
                    trough_us, trough_q = int(t[k]), float(q[k])
            if not len(hit):
                if timed_out:
                    return done("timeout")
                continue
            i = upto
            out["cross_us"], out["cross_price"] = int(t[i]), float(p[i])
            peak_us, peak_q = int(t[i]), float(q[i])
        seg = q[i:]
        run_peak = np.maximum.accumulate(np.maximum(seg, peak_q))     # carries the peak across chunks
        below = np.flatnonzero(seg < run_peak - pullback)
        stop = i + int(below[0]) if len(below) else len(q)
        if stop > i:
            k = i + int(np.argmax(q[i:stop]))
            if q[k] > peak_q:
                peak_us, peak_q = int(t[k]), float(q[k])
            out["tick_count"] += stop - i
        if len(below):
            out["end_us"], out["end_price"] = int(t[stop]), float(p[stop])
            return done("ended")
        if timed_out:
            return done("timeout")
    return done("open")


#!================================================================================(80)
#! the scan
#!--------------------------------------------------------------------------------(80)
def _thresholds(windows: pl.DataFrame, value: float | str, what: str) -> pl.Expr:
    """ A threshold as an expression over `windows`: a positive number or a column name. """
    if isinstance(value, str):
        if value not in windows.columns:
            raise ValueError(f"{what}: no column {value!r} in windows")
        bad = windows.filter(pl.col(value) <= 0).height
        if bad:
            raise ValueError(f"{what}: column {value!r} has {bad} values <= 0")
        return pl.col(value).cast(pl.Float64)
    if value <= 0:
        raise ValueError(f"{what} must be positive, got {value}")
    return pl.lit(float(value), dtype=pl.Float64)


def _scan_side(windows: pl.DataFrame, ticks: TickArrays, side: Side, n_expr: pl.Expr, r_expr: pl.Expr,
               pip: float, max_duration: timedelta | None) -> list[dict]:
    sign = _SIGN[side]
    cand = (
        windows.select("t_start", "t_end", "open", "close", n_expr.alias("_n"), r_expr.alias("_r"))
        .filter(pl.col("_n").is_not_null() & pl.col("_r").is_not_null()
                & (sign * (pl.col("close") - pl.col("open")) / pip > pl.col("_n")))
        .sort("t_start")
    )
    starts = cand["t_start"].dt.epoch("us").to_numpy()
    ends = cand["t_end"].dt.epoch("us").to_numpy()
    opens = cand["open"].to_numpy()
    ns, rs = cand["_n"].to_numpy(), cand["_r"].to_numpy()
    limit = None if max_duration is None else int(max_duration / timedelta(microseconds=1))

    rows, i = [], 0
    while i < len(starts):
        s, n, r = int(starts[i]), float(ns[i]), float(rs[i])
        level = float(opens[i]) + sign * n * pip
        m = _follow(ticks, s, float(opens[i]), level, r * pip, None if limit is None else s + limit, sign)
        rows.append({"window_start": s, "window_end": int(ends[i]), "side": side, "start_time": s,
                     "start_price": float(opens[i]), "n_pips": n, "level": level, "r_pips": r, **m})
        if m["status"] == "ended":
            resume = m["end_us"]
        elif m["status"] == "timeout":
            resume = s + limit
        else:
            break
        i = int(np.searchsorted(starts, resume, side="left"))
    return rows


def scan_moves(
    windows: pl.DataFrame,
    ticks: TickArrays | pl.DataFrame | pl.LazyFrame,
    *,
    side: Side | Literal["both"],
    n_pips: float | str,
    pip: float,
    r_pips: float | str | None = None,
    price: Price = "mid",
    max_duration: timedelta | None = None,
) -> pl.DataFrame:
    """ Moves on one side, or both (see the module docstring). `windows` needs
        t_start, t_end, open, close (from `grid_windows`, same `price`).
        `n_pips` / `r_pips` are numbers or column names of `windows`; `r_pips`
        (default: `n_pips`) is the pullback from the peak that ends a move.
        With side="both" the two scans are stacked, sorted by start_time. """
    sides: tuple[Side, ...] = ("buy", "sell") if side == "both" else (side,)
    if any(s not in _SIGN for s in sides):
        raise ValueError(f"side must be 'buy', 'sell' or 'both', got {side!r}")
    n_expr = _thresholds(windows, n_pips, "n_pips")
    r_expr = n_expr if r_pips is None else _thresholds(windows, r_pips, "r_pips")
    if not isinstance(ticks, TickArrays):
        ticks = TickArrays.from_frame(ticks, price)

    rows = [r for s in sides for r in _scan_side(windows, ticks, s, n_expr, r_expr, pip, max_duration)]
    out = _frame(rows, pip)
    return out.sort("start_time", "side") if len(sides) > 1 else out


def buy_moves(windows: pl.DataFrame, ticks: TickArrays | pl.DataFrame | pl.LazyFrame, **kw) -> pl.DataFrame:
    """ `scan_moves(..., side="buy")`. """
    return scan_moves(windows, ticks, side="buy", **kw)


def sell_moves(windows: pl.DataFrame, ticks: TickArrays | pl.DataFrame | pl.LazyFrame, **kw) -> pl.DataFrame:
    """ `scan_moves(..., side="sell")`. """
    return scan_moves(windows, ticks, side="sell", **kw)


def _frame(rows: list[dict], pip: float) -> pl.DataFrame:
    us, f = pl.Int64, pl.Float64
    schema = {"window_start": us, "window_end": us, "side": pl.String, "start_time": us, "start_price": f,
              "n_pips": f, "level": f, "r_pips": f, "trough_us": us, "trough_price": f,
              "cross_us": us, "cross_price": f, "end_us": us, "end_price": f, "peak_us": us, "peak_price": f,
              "tick_count": pl.UInt32, "status": pl.String}
    df = pl.DataFrame(rows, schema=schema)
    to_dt = lambda c: pl.from_epoch(pl.col(c), time_unit="us").dt.replace_time_zone("UTC")
    sign = pl.when(pl.col("side") == "sell").then(-1.0).otherwise(1.0)
    return df.select(
        to_dt("window_start").alias("window_start"),
        to_dt("window_end").alias("window_end"),
        "side",
        to_dt("start_time").alias("start_time"),
        "start_price",
        "n_pips",
        "level",
        "r_pips",
        to_dt("trough_us").alias("trough_time"),
        "trough_price",
        to_dt("cross_us").alias("cross_time"),
        "cross_price",
        to_dt("end_us").alias("end_time"),
        "end_price",
        to_dt("peak_us").alias("peak_time"),
        "peak_price",
        (sign * (pl.col("peak_price") - pl.col("start_price")) / pip).alias("peak_pips"),
        (sign * (pl.col("peak_price") - pl.col("trough_price")) / pip).alias("move_pips"),
        "tick_count",
        "status",
    )


#!================================================================================(80)
#! labels: is a move coming?
#!--------------------------------------------------------------------------------(80)
def label_windows(
    windows: pl.DataFrame,
    moves: pl.DataFrame,
    *,
    horizon: timedelta,
    at: str = "trough_time",
) -> pl.DataFrame:
    """ `windows` with, per side found in `moves`:
            next_<side>      time of the next move (its `at` column) at or after t_start
            <side>_ahead     bool: that move begins within `horizon` of t_start
        plus `move_ahead` (any side). Moves without a `side` column count as buy
        moves. The label looks forward from t_start only: build features from
        data at or before t_start. """
    if horizon <= timedelta(0):
        raise ValueError(f"horizon must be positive, got {horizon}")
    if "side" not in moves.columns:
        moves = moves.with_columns(pl.lit("buy").alias("side"))
    sides = ("buy", "sell") if (moves["side"] == "sell").any() or moves.is_empty() else ("buy",)

    out = windows.sort("t_start")
    for side in sides:
        nxt = f"next_{side}"
        ev = moves.filter(pl.col("side") == side).select(pl.col(at).alias(nxt)).drop_nulls().sort(nxt)
        out = (
            out.join_asof(ev, left_on="t_start", right_on=nxt, strategy="forward", coalesce=False)
            .with_columns(((pl.col(nxt) - pl.col("t_start")) <= horizon).fill_null(False).alias(f"{side}_ahead"))
        )
    return out.with_columns(pl.any_horizontal([f"{s}_ahead" for s in sides]).alias("move_ahead"))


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


def lake_moves(
    lake: Lake,
    symbol: str,
    windows: pl.DataFrame,
    *,
    side: Side | Literal["both"] = "both",
    n_pips: float | str,
    r_pips: float | str | None = None,
    price: Price = "mid",
    max_duration: timedelta | None = None,
    source: str = "dukascopy",
    market: str = "forex",
) -> pl.DataFrame:
    """ `scan_moves` for one symbol, reading lake/raw ticks as the scan needs them.
        Adds `symbol`. """
    ticks = lake_ticks(lake, symbol, price=price, source=source, market=market)
    moves = scan_moves(windows, ticks, side=side, n_pips=n_pips, pip=pip_size(symbol), r_pips=r_pips,
                       price=price, max_duration=max_duration)
    return moves.with_columns(pl.lit(symbol, dtype=pl.String).alias("symbol"))


def lake_buy_moves(lake: Lake, symbol: str, windows: pl.DataFrame, **kw) -> pl.DataFrame:
    """ `lake_moves(..., side="buy")`. """
    return lake_moves(lake, symbol, windows, side="buy", **kw)
