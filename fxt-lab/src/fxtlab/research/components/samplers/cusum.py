#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.samplers.cusum`

sampler/cusum@1: two-sided CUSUM on volatility-normalised log returns.
Ported from v1's `CUSUMSampler` (research_v1, removed), same defaults, same output
(tests/fxt/research/golden holds v1's outputs).

    r_t  = log(p_t / p_{t-1})
    z_t  = r_t / vol_{t-1}              vol = EWMA of r^2 (span, warmup), through the previous bar
    S_up = max(0, S_up + z), S_dn = min(0, S_dn + z)
    fire when S_up > h (direction +1) or S_dn < -h (-1); then reset both to 0

Warmup bars (no vol yet) contribute z = 0. Extras: `ret`, `z`, `vol`.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import numpy as np
import polars as pl
from pydantic import Field

from fxtlab.research.core import Inputs, component

from .base import SamplerConfig, events_from_fires

__all__ = ["CusumSampler", "cusum_trace", "ewma_vol"]


#!================================================================================(80)
#! config
#!--------------------------------------------------------------------------------(80)
@component(kind="sampler", name="cusum", version=1)
class CusumSampler(SamplerConfig):
    """ Two-sided CUSUM on volatility-normalised log returns; fires when either
        cumulative sum passes ±h, then resets both. """

    h: float = Field(3.0, gt=0, description="threshold, in vol units")
    vol_span: int = Field(24, ge=1, description="EWMA span of squared returns, bars")
    vol_warmup: int = Field(24, ge=0, description="bars before vol is defined")
    vol_floor: float = Field(1e-6, gt=0, description="lower bound on vol")

    def label(self) -> str:
        return f"cusum_h{self.h:g}"


#!================================================================================(80)
#! math (pure; usable from notebooks)
#!--------------------------------------------------------------------------------(80)
def ewma_vol(bars: pl.DataFrame, *, price: str, span: int, warmup: int, floor: float) -> pl.Series:
    """ EWMA vol of log returns, one value per bar (null during warmup).
        vol_t uses returns up to and including bar t, so it's known at bar t's close. """
    r2 = pl.col(price).log().diff().pow(2)
    vol = pl.max_horizontal(r2.ewm_mean(span=span, adjust=False, ignore_nulls=True).sqrt(), pl.lit(floor))
    vol = pl.when(pl.int_range(pl.len()) >= warmup).then(vol)
    return bars.select(vol.alias("vol")).to_series()


def cusum_trace(bars: pl.DataFrame, cfg: CusumSampler) -> pl.DataFrame:
    """ Per-bar CUSUM state for bars with close-time `t`, sorted:
        t, ret, vol, z, s_up, s_dn, direction (0 on bars that didn't fire).
        `s_up` / `s_dn` are the sums before any reset. """
    vol = ewma_vol(bars, price=cfg.price, span=cfg.vol_span, warmup=cfg.vol_warmup, floor=cfg.vol_floor)
    df = (
        bars.select("t", pl.col(cfg.price).log().diff().alias("ret"))
        .with_columns(vol.shift(1).alias("vol"))                 # vol through the previous bar
        .with_columns((pl.col("ret") / pl.col("vol")).alias("z"))
    )
    z = df["z"].fill_null(0.0).to_numpy()
    up, dn = np.zeros(len(z)), np.zeros(len(z))
    fired = np.zeros(len(z), dtype=np.int8)
    s_up = s_dn = 0.0
    h = cfg.h
    for i, zi in enumerate(z):
        s_up, s_dn = max(0.0, s_up + zi), min(0.0, s_dn + zi)
        up[i], dn[i] = s_up, s_dn
        if s_up > h:
            fired[i], s_up, s_dn = 1, 0.0, 0.0
        elif s_dn < -h:
            fired[i], s_up, s_dn = -1, 0.0, 0.0
    return df.with_columns(pl.Series("s_up", up), pl.Series("s_dn", dn), pl.Series("direction", fired))


#!================================================================================(80)
#! implementation
#!--------------------------------------------------------------------------------(80)
@CusumSampler.implementation
def detect(inputs: Inputs, cfg: CusumSampler) -> pl.DataFrame:
    bars = cfg.bars(inputs)
    fired = cusum_trace(bars, cfg).filter(pl.col("direction") != 0).select("t", "direction", "ret", "z", "vol")
    return events_from_fires(fired, bars, cfg.price)


