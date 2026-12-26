#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.sources.donchian`: Donchian channel breakout (Turtle-style)

    cfg   = DonchianConfig(channel=20, stop_atr=2.0)
    props = donchian_proposals(md.hours, cfg, "EURJPY")

Rule, on mid bars of `interval` (values known at the bar's close, the proposal time):

    upper = highest mid_high of the previous `channel` bars (not including this one)
    lower = lowest  mid_low  of the previous `channel` bars
    long  when mid_close > upper     short when mid_close < lower     (side_rule="follow")
    stop  = mid_close -/+ stop_atr x ATR(atr_bars)                     no take-profit

With `first_only`, a signal fires only when the previous bar closed inside its own
channel, so a run of closes beyond the channel is one proposal, not one per bar.
Interval, stop, side rule and trend filter are shared with every bar source
(`sources.bar`). Bars are bars of data: weekends and holidays don't count.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Literal

import polars as pl
from pydantic import Field

from .bar import BarSourceConfig, apply_trend_filter, bars_for, signal_proposals, trend_states

__all__ = ["DonchianConfig", "donchian_proposals", "trend_states", "apply_trend_filter"]


class DonchianConfig(BarSourceConfig):
    kind: Literal["donchian"] = "donchian"
    channel: int = Field(20, ge=2)
    first_only: bool = True

    @property
    def label(self) -> str:
        return f"donchian_{self.channel}{self._suffix()}"


def donchian_proposals(hours: pl.DataFrame, cfg: DonchianConfig, symbol: str) -> pl.DataFrame:
    """ Proposals from hourly bars (needs time, mid_high, mid_low, mid_close, mid_open). """
    n = cfg.channel
    df = (
        bars_for(hours, cfg)
        .with_columns(
            pl.col("mid_high").rolling_max(n, min_samples=n).shift(1).alias("upper"),
            pl.col("mid_low").rolling_min(n, min_samples=n).shift(1).alias("lower"),
        )
        .with_columns(
            pl.when(pl.col("mid_close") > pl.col("upper")).then(1)
            .when(pl.col("mid_close") < pl.col("lower")).then(-1)
            .otherwise(0).alias("direction")
        )
    )
    if cfg.first_only:
        df = df.filter(pl.col("direction") != pl.col("direction").shift(1).fill_null(0))
    return signal_proposals(hours, cfg, symbol, df)
