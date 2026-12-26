#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.sources.classic`: two more long-used entries, of opposite styles

    ma_cross     trend-following: the fast EMA crosses the slow EMA
                 long when EMA(fast) crosses above EMA(slow), short when it crosses below
    rsi_revert   mean reversion: RSI leaves an extreme zone
                 long when RSI(n) crosses back above `low` (was oversold), short when it
                 crosses back below `high` (was overbought)

Both fire once per cross, on mid closes of `interval` bars, with the same stop, side
rule and trend filter as every bar source (`sources.bar`). RSI is Wilder's (smoothing
1 / n). EMAs start after `slow` bars, RSI after `n` bars.

    props = ma_cross_proposals(md.hours, MACrossConfig(fast=20, slow=50), "EURJPY")
    props = rsi_revert_proposals(md.hours, RSIRevertConfig(), "EURJPY")
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Literal

import polars as pl
from pydantic import Field, model_validator

from .bar import BarSourceConfig, bars_for, signal_proposals

__all__ = ["MACrossConfig", "ma_cross_proposals", "RSIRevertConfig", "rsi_revert_proposals", "rsi"]


class MACrossConfig(BarSourceConfig):
    kind: Literal["ma_cross"] = "ma_cross"
    fast: int = Field(20, ge=2)
    slow: int = Field(50, ge=3)

    @model_validator(mode="after")
    def _check(self) -> MACrossConfig:
        if self.fast >= self.slow:
            raise ValueError("fast must be shorter than slow")
        return self

    @property
    def label(self) -> str:
        return f"ma_{self.fast}_{self.slow}{self._suffix()}"


def ma_cross_proposals(hours: pl.DataFrame, cfg: MACrossConfig, symbol: str) -> pl.DataFrame:
    c = pl.col("mid_close")
    df = (
        bars_for(hours, cfg)
        .with_columns(c.ewm_mean(span=cfg.fast, adjust=False, min_samples=cfg.slow).alias("ema_f"),
                      c.ewm_mean(span=cfg.slow, adjust=False, min_samples=cfg.slow).alias("ema_s"))
        .with_columns((pl.col("ema_f") - pl.col("ema_s")).sign().alias("state"))
        .with_columns(
            pl.when((pl.col("state") > 0) & (pl.col("state").shift(1) < 0)).then(1)
            .when((pl.col("state") < 0) & (pl.col("state").shift(1) > 0)).then(-1)
            .otherwise(0).alias("direction")
        )
    )
    return signal_proposals(hours, cfg, symbol, df)


class RSIRevertConfig(BarSourceConfig):
    kind: Literal["rsi_revert"] = "rsi_revert"
    n: int = Field(14, ge=2)
    low: float = Field(30.0, gt=0, lt=50)
    high: float = Field(70.0, gt=50, lt=100)

    @property
    def label(self) -> str:
        return f"rsi_{self.n}_{self.low:g}_{self.high:g}{self._suffix()}"


def rsi(close: pl.Expr, n: int) -> pl.Expr:
    """ Wilder's RSI (0-100) of a close series. """
    d = close.diff()
    up = d.clip(lower_bound=0).ewm_mean(alpha=1 / n, adjust=False, min_samples=n)
    dn = (-d).clip(lower_bound=0).ewm_mean(alpha=1 / n, adjust=False, min_samples=n)
    return pl.when(dn == 0).then(100.0).otherwise(100 - 100 / (1 + up / dn))


def rsi_revert_proposals(hours: pl.DataFrame, cfg: RSIRevertConfig, symbol: str) -> pl.DataFrame:
    r, prev = pl.col("rsi"), pl.col("rsi").shift(1)
    df = (
        bars_for(hours, cfg)
        .with_columns(rsi(pl.col("mid_close"), cfg.n).alias("rsi"))
        .with_columns(
            pl.when((prev < cfg.low) & (r >= cfg.low)).then(1)
            .when((prev > cfg.high) & (r <= cfg.high)).then(-1)
            .otherwise(0).alias("direction")
        )
    )
    return signal_proposals(hours, cfg, symbol, df)
