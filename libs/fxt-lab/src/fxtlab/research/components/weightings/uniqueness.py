#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.weightings.uniqueness`

weighting/uniqueness@1: overlapping labels are partly the same observation, so
each one gets credit for the share of its life it doesn't share
(López de Prado, AFML ch. 4).

    life_i        = [t0_i, max(t1_i, t0_i + min_life)) on the business clock
    concurrency_t = number of lives covering t                     (sweep line, O(n log n))
    uniqueness_i  = time-weighted mean of 1 / concurrency over life_i   ∈ (0, 1]
    weight_i      = uniqueness_i · |ret_i|   (return attribution), rescaled to mean 1
    weight_uniq_i = uniqueness_i, rescaled to mean 1

`min_life` keeps every life longer than zero (a barrier hit in the event's own
first minute). Concurrency is per (symbol, labels artifact): one labels config
is one strategy. Extras: `life_hours`, `mean_concurrency`.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import timedelta

import numpy as np
import polars as pl
from pydantic import Field

from fxtlab.research.core import Inputs, component

from .base import WeightingConfig, business_coord, rescale_mean_one

__all__ = ["UniquenessWeights", "uniqueness"]


@component(kind="weighting", name="uniqueness", version=1)
class UniquenessWeights(WeightingConfig):
    """ Average uniqueness of each label's life on the business clock, optionally
        times |return|; both weightings stored, each with mean 1. """

    min_life_minutes: float = Field(1.0, gt=0, description="shortest life, minutes")
    return_attribution: bool = Field(True, description="weight = uniqueness · |ret| (else uniqueness)")


def uniqueness(start: np.ndarray, end: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """ (uniqueness, mean_concurrency) for lives [start, end) (business positions, end > start).
        Sweep line over the sorted endpoints. """
    n = len(start)
    if n == 0:
        return np.zeros(0), np.zeros(0)
    points, inv = np.unique(np.concatenate([start, end]), return_inverse=True)
    si, ei = inv[:n], inv[n:]
    delta = np.zeros(len(points))
    np.add.at(delta, si, 1.0)
    np.add.at(delta, ei, -1.0)
    conc = np.cumsum(delta)[:-1]                       # concurrency on [points[j], points[j+1])
    seg = np.diff(points)
    with np.errstate(divide="ignore", invalid="ignore"):
        inv_c = np.where(conc > 0, seg / conc, 0.0)
    cum_inv = np.concatenate([[0.0], np.cumsum(inv_c)])
    cum_c = np.concatenate([[0.0], np.cumsum(seg * conc)])
    life = end - start
    return (cum_inv[ei] - cum_inv[si]) / life, (cum_c[ei] - cum_c[si]) / life


@UniquenessWeights.implementation
def compute(inputs: Inputs, cfg: UniquenessWeights) -> pl.DataFrame:
    labels = inputs.upstream("labels").sort("t0", "event_id")
    clock = cfg.clock(inputs)
    ok = (labels["status"] == "ok").to_numpy()
    t_end = labels.select(pl.max_horizontal(
        pl.col("t1"), pl.col("t0") + timedelta(minutes=cfg.min_life_minutes)).alias("e"))["e"]

    start = business_coord(labels["t0"], clock, cfg.clock_width)
    end = business_coord(t_end, clock, cfg.clock_width)
    ok &= np.isfinite(start) & np.isfinite(end) & (end > start)

    u = np.full(labels.height, np.nan)
    mc = np.full(labels.height, np.nan)
    u[ok], mc[ok] = uniqueness(start[ok], end[ok])
    ret = np.abs(labels["ret"].fill_null(np.nan).to_numpy().astype(np.float64))
    raw = u * ret if cfg.return_attribution else u.copy()
    hours = (end - start) * (cfg.clock_width / timedelta(hours=1))

    def col(name: str, values: np.ndarray) -> pl.Series:
        v = np.where(ok, values, np.nan)
        return pl.Series(name, v, dtype=pl.Float64).fill_nan(None)

    return pl.DataFrame([
        labels["event_id"], labels["t0"],
        col("life_start", start), col("life_end", end), col("uniqueness", u),
        col("weight", rescale_mean_one(np.where(ok, raw, np.nan))),
        col("weight_uniq", rescale_mean_one(np.where(ok, u, np.nan))),
        col("life_hours", hours), col("mean_concurrency", mc),
    ])
