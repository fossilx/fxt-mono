#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p01_sr_zones: zones from several candle durations

    tfs = {name: timeframe(bars, every, atr_mult=4) for name, every in
           {"1h": None, "4h": "4h", "1d": "1d", "1w": "1w"}.items()}
    z   = zones_multi(tfs, as_of=i, width=0.5, weights={"1h": 1, "4h": 2, "1d": 4, "1w": 8})

Each timeframe runs the same zigzag on its own candles (resampled from the
base bars until longer bars exist in the lake), with its own ATR. Everything
is then put back on the base-bar clock:

    pivots       idx / confirm_idx in base bars; a higher-timeframe pivot is
                 only known once its confirming candle has CLOSED
    scale        that timeframe's ATR as of each base bar, from the last
                 completed candle (so zone widths grow with the timeframe)

`zones_multi` builds zones per timeframe (width / max_width in that
timeframe's ATR) and merges them with `sr.combine_zones`: a weight per
timeframe and a confluence count (other timeframes with an overlapping zone).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl

from fxtlab.apps.research.manual.common.bars import atr, resample_bars
from fxtlab.apps.research.manual.common.pivots import to_base, zigzag

from .sr import combine_zones, zones_at

__all__ = ["Timeframe", "timeframe", "zones_multi"]


@dataclass(frozen=True)
class Timeframe:
    every: str | None           # None = the base bars themselves
    candles: pl.DataFrame       # the bars the zigzag ran on
    pivots: pl.DataFrame        # re-indexed to base bars
    scale: np.ndarray           # this timeframe's ATR, per base bar (causal)


def timeframe(bars: pl.DataFrame, every: str | None, *, atr_mult: float = 4.0, atr_span: int = 14,
              offset: str = "0h") -> Timeframe:
    """ Zigzag pivots and ATR of `bars` resampled to `every` (None: as is), on the base-bar clock. """
    if every is None:
        return Timeframe(None, bars, zigzag(bars, atr_mult=atr_mult, atr_span=atr_span), atr(bars, atr_span))
    htf = resample_bars(bars, every, offset=offset)
    piv = to_base(zigzag(htf, atr_mult=atr_mult, atr_span=atr_span), htf)
    a_htf = atr(htf, atr_span)
    last = htf["base_last"].to_numpy()
    # for base bar i: the last candle with base_last <= i (completed); before the first one, use the first
    k = np.searchsorted(last, np.arange(bars.height), side="right") - 1
    scale = a_htf[np.clip(k, 0, len(a_htf) - 1)]
    return Timeframe(every, htf, piv, scale)


def zones_multi(
    tfs: dict[str, Timeframe],
    as_of: int,
    *,
    width: float = 0.5,
    max_width: float | None = None,
    lookback: int | None = None,
    half_life: float | None = None,
    weights: dict[str, float] | None = None,
) -> pl.DataFrame:
    """ Zones known at base bar `as_of` from every timeframe, merged (see module doc).

        `lookback` and `half_life` are in base bars. With `half_life=None`,
        each timeframe uses 500 of its own candles' worth of base bars, so a
        weekly level doesn't fade as fast as an hourly one.
    """
    out = {}
    for name, tf in tfs.items():
        s = tf.scale[as_of]
        hl = half_life
        if hl is None:
            per = (tf.candles["base_last"] - tf.candles["base_first"] + 1).mean() if tf.every else 1.0
            hl = 500.0 * float(per)
        out[name] = zones_at(tf.pivots, as_of, width=width * s, lookback=lookback, half_life=hl,
                             max_width=None if max_width is None else max_width * s)
    return combine_zones(out, weights)
