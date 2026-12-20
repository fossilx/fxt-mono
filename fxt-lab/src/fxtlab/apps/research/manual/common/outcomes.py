#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual`: what happened after an event

    out = forward_moves(bars, idx=[...], side=[+1, -1, ...], horizon=24, scale=atr(bars))

For each event at bar `idx` (entered at that bar's close), in the direction
`side`, over the next `horizon` bars:

    ret         close[idx + horizon] - close[idx], signed by side, in units of `scale[idx]`
    mfe / mae   best / worst excursion (bar highs/lows) over the horizon, same units

Events too close to the end of the data get nulls. A crude first look, with
no costs; real tests go through fxtlab.research (labelers, backtests).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import polars as pl

from .bars import as_arrays

__all__ = ["forward_moves", "random_like"]


def forward_moves(
    bars: pl.DataFrame,
    idx: Sequence[int],
    side: Sequence[int],
    horizon: int,
    scale: np.ndarray | None = None,
) -> pl.DataFrame:
    high, low, close = as_arrays(bars)
    n = len(close)
    sc = np.ones(n) if scale is None else np.asarray(scale, dtype=float)
    ret, mfe, mae = [], [], []
    for i, s in zip(idx, side, strict=True):
        j = i + horizon
        if i < 0 or j >= n or sc[i] <= 0:
            ret.append(None), mfe.append(None), mae.append(None)
            continue
        hh, ll = high[i + 1:j + 1].max(), low[i + 1:j + 1].min()
        up, dn = (hh - close[i]) / sc[i], (ll - close[i]) / sc[i]
        ret.append(float(s * (close[j] - close[i]) / sc[i]))
        mfe.append(float(up if s > 0 else -dn))
        mae.append(float(dn if s > 0 else -up))
    return pl.DataFrame({
        "idx": pl.Series(list(idx), dtype=pl.Int64), "side": pl.Series(list(side), dtype=pl.Int8),
        "ret": pl.Series(ret, dtype=pl.Float64), "mfe": pl.Series(mfe, dtype=pl.Float64),
        "mae": pl.Series(mae, dtype=pl.Float64),
    })


def random_like(n_bars: int, idx: Sequence[int], side: Sequence[int], seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """ A control: as many events, same side mix, at uniformly random bars. """
    rng = np.random.default_rng(seed)
    k = len(idx)
    lo = int(min(idx)) if k else 0
    hi = int(max(idx)) + 1 if k else n_bars
    return rng.integers(lo, hi, size=k), rng.permutation(np.asarray(side))
