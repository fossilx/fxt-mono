#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.sources.random_entry`: random proposals (the control)

    rate  = matched_rate(donchian_props, md.hours)        # proposals per hourly bar
    cfg   = RandomEntryConfig(rate=rate, seed=0)
    props = random_proposals(md.hours, cfg, "EURJPY")

Each hourly bar close fires with probability `rate`, in a random direction (or a
fixed one with `side=+1/-1`, the control for a one-sided study), with
the same ATR stop rule as the real source. The draws are a splitmix64 hash of
(seed, bar time), so a bar's draw never depends on which other bars exist.

On a driftless market, no management makes random entries profitable on average
(they lose the spread); the tests check exactly that on random walks. On a real
pair with a trend, random entries on the trend's side do make money, more so
under trailing exits that let those winners run: that's the market, not a bug.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import numpy as np
import polars as pl
from typing import Literal

from pydantic import Field

from ..indicators import TF_HOURS, resample
from ..market import atr_table
from .base import SourceConfig, finish_proposals

__all__ = ["RandomEntryConfig", "random_proposals", "matched_rate", "splitmix64"]

_M = np.uint64(0xFFFFFFFFFFFFFFFF)


def splitmix64(x: np.ndarray) -> np.ndarray:
    """ Vectorized splitmix64 finalizer on uint64. """
    with np.errstate(over="ignore"):
        z = (x.astype(np.uint64) + np.uint64(0x9E3779B97F4A7C15)) & _M
        z = ((z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)) & _M
        z = ((z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)) & _M
        return z ^ (z >> np.uint64(31))


def _uniform(seed: int, salt: int, t_us: np.ndarray) -> np.ndarray:
    with np.errstate(over="ignore"):
        key = t_us.astype(np.uint64) ^ splitmix64(np.array([seed * 1_000_003 + salt], dtype=np.uint64))[0]
    return (splitmix64(key) >> np.uint64(11)).astype(np.float64) / float(1 << 53)


class RandomEntryConfig(SourceConfig):
    rate: float = Field(0.02, gt=0, le=1)
    seed: int = Field(0, ge=0)
    atr_bars: int = Field(20, ge=1)
    stop_atr: float = Field(2.0, gt=0)
    #: 0 = random side; +1 / -1 = every proposal on that side (a control for a one-sided study)
    side: Literal[-1, 0, 1] = 0
    #: fire at closes of bars of this size, stop in ATRs of the same bars (match the real source)
    interval: Literal["1HOUR", "4HOUR"] = "1HOUR"

    @property
    def label(self) -> str:
        tag = {0: "", 1: "_long", -1: "_short"}[self.side]
        return f"random_p{self.rate:.4g}_s{self.seed}{tag}"


def matched_rate(proposals: pl.DataFrame, hours: pl.DataFrame, interval: str = "1HOUR") -> float:
    """ Proposals per bar of `interval`: the rate that gives a random source the same frequency. """
    return proposals.height / max(resample(hours, TF_HOURS[interval]).height, 1)


def random_proposals(hours: pl.DataFrame, cfg: RandomEntryConfig, symbol: str) -> pl.DataFrame:
    atr = atr_table(hours, cfg.atr_bars, TF_HOURS[cfg.interval])
    df = resample(hours, TF_HOURS[cfg.interval]).sort("time").select(pl.col("close_time").alias("time"), "mid_close")
    t_us = df["time"].dt.epoch("us").to_numpy()
    fire = _uniform(cfg.seed, 1, t_us) < cfg.rate
    if cfg.side:
        side = np.full(len(t_us), cfg.side, dtype=np.int8)
    else:
        side = np.where(_uniform(cfg.seed, 2, t_us) < 0.5, 1, -1).astype(np.int8)
    return finish_proposals(
        df.with_columns(pl.Series("side", side), pl.Series("fire", fire))
        .filter(pl.col("fire"))
        .join(atr, left_on="time", right_on="close_time", how="inner")
        .select("time", "side", (pl.col("mid_close") - pl.col("side") * cfg.stop_atr * pl.col("atr")).alias("stop_loss")),
        cfg, symbol,
    )
