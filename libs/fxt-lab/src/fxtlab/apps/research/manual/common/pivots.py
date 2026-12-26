#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual`: zigzag swing pivots

    piv = zigzag(bars, pct=0.005)               # reverse by 0.5% of price
    piv = zigzag(bars, atr_mult=3, atr_span=14) # reverse by 3 x ATR (adapts to volatility)

One row per swing point, alternating high/low:

    idx, time, price        where the swing is (the bar holding the extreme)
    kind                    +1 swing high, -1 swing low
    confirm_idx/time        the bar at which the swing became known: the first
                            bar whose low (after a high) or high (after a low)
                            is `threshold` away from the extreme
    leg                     price - previous pivot's price (signed)

Only use a pivot at or after `confirm_idx`. The last extreme, still forming,
is not in the table (it could keep extending).

Highs are measured on bar highs and lows on bar lows. If a single bar both
makes a new extreme and reverses by the threshold, its high/low order inside
the bar is unknown; the extreme wins (the reversal is checked on the next bar).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import numpy as np
import polars as pl

from .bars import as_arrays, atr

__all__ = ["zigzag", "known_at", "to_base"]


#!================================================================================(80)
#! zigzag
#!--------------------------------------------------------------------------------(80)
def _thresholds(bars: pl.DataFrame, pct: float | None, atr_mult: float | None, atr_span: int) -> np.ndarray:
    if (pct is None) == (atr_mult is None):
        raise ValueError("give exactly one of pct= or atr_mult=")
    if pct is not None:
        return bars["close"].to_numpy().astype(float) * pct
    return atr(bars, atr_span) * atr_mult


def zigzag(
    bars: pl.DataFrame,
    *,
    pct: float | None = None,
    atr_mult: float | None = None,
    atr_span: int = 14,
) -> pl.DataFrame:
    """ Confirmed swing pivots (see module doc). `bars`: time, high, low, close. """
    high, low, _close = as_arrays(bars)
    thr = _thresholds(bars, pct, atr_mult, atr_span)
    n = len(high)

    rows: list[tuple[int, float, int, int]] = []     # idx, price, kind, confirm_idx
    if n < 2:
        return _frame(bars, rows)

    # direction unknown at first: track both extremes until one side reverses
    hi_i, lo_i = 0, 0
    trend = 0                                        # +1 looking for a high, -1 for a low
    for i in range(1, n):
        if trend == 0:
            if high[i] > high[hi_i]:
                hi_i = i
            if low[i] < low[lo_i]:
                lo_i = i
            if high[hi_i] - low[i] >= thr[i] and hi_i < i:
                rows.append((hi_i, high[hi_i], +1, i))
                trend, lo_i = -1, i
            elif high[i] - low[lo_i] >= thr[i] and lo_i < i:
                rows.append((lo_i, low[lo_i], -1, i))
                trend, hi_i = +1, i
        elif trend == +1:                            # last pivot was a low; extending a high
            if high[i] > high[hi_i]:
                hi_i = i
            elif high[hi_i] - low[i] >= thr[i]:
                rows.append((hi_i, high[hi_i], +1, i))
                trend, lo_i = -1, i
        else:                                        # last pivot was a high; extending a low
            if low[i] < low[lo_i]:
                lo_i = i
            elif high[i] - low[lo_i] >= thr[i]:
                rows.append((lo_i, low[lo_i], -1, i))
                trend, hi_i = +1, i
    return _frame(bars, rows)


def _frame(bars: pl.DataFrame, rows: list[tuple[int, float, int, int]]) -> pl.DataFrame:
    idx = [r[0] for r in rows]
    cidx = [r[3] for r in rows]
    t = bars["time"]
    df = pl.DataFrame({
        "idx": pl.Series(idx, dtype=pl.Int64),
        "time": t.gather(idx) if idx else t.clear(),
        "price": pl.Series([r[1] for r in rows], dtype=pl.Float64),
        "kind": pl.Series([r[2] for r in rows], dtype=pl.Int8),
        "confirm_idx": pl.Series(cidx, dtype=pl.Int64),
        "confirm_time": t.gather(cidx) if cidx else t.clear(),
    })
    return df.with_columns((pl.col("price") - pl.col("price").shift(1)).alias("leg"))


def known_at(pivots: pl.DataFrame, i: int) -> pl.DataFrame:
    """ Pivots already confirmed at bar `i` (what a trader could see at its close). """
    return pivots.filter(pl.col("confirm_idx") <= i)


def to_base(pivots: pl.DataFrame, htf: pl.DataFrame) -> pl.DataFrame:
    """ Pivots found on resampled candles (`bars.resample_bars`), re-indexed to the base bars.

        idx           -> first base bar of the candle holding the extreme
        confirm_idx   -> LAST base bar of the confirming candle: the higher-timeframe
                         pivot is only known once that candle has closed
        time / confirm_time keep the candle times. Prices are unchanged.
    """
    first = htf["base_first"].to_numpy()
    last = htf["base_last"].to_numpy()
    return pivots.with_columns(
        pl.Series("idx", first[pivots["idx"].to_numpy()], dtype=pl.Int64),
        pl.Series("confirm_idx", last[pivots["confirm_idx"].to_numpy()], dtype=pl.Int64),
    )
