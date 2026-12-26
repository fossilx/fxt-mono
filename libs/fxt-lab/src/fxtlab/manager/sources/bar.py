#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.sources.bar`: what every bar-signal source shares

A bar-signal source looks at resampled bars (1-hour or 4-hour) and fires +1 / -1
at some bar closes. Everything else is common and lives here:

    interval        "1HOUR" / "4HOUR": the bars the signal reads; the stop uses ATR of the same bars
    stop_atr        initial stop = close -/+ stop_atr x ATR(atr_bars)
    side_rule       "follow" trades the signal's direction, "fade" the opposite
    trend_filter    keep only signals with / against the trend state on `trend_tf` ("none" keeps all)

    signal_proposals(hours, cfg, symbol, direction)   -> a checked proposals table
    trend_states(hours, frame, cfg)                    -> frame + the trend state known at each time
    apply_trend_filter(hours, props, cfg)              -> props kept by cfg.trend_filter

A new source = a BarSourceConfig subclass with a `kind` literal and a function
that turns bars into a `direction` column (+1 / -1 / 0), registered in SOURCES.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Literal

import polars as pl
from pydantic import Field

from ..indicators import TF_HOURS, resample, trend_table
from ..market import atr_table
from .base import SourceConfig, finish_proposals

__all__ = ["BarSourceConfig", "signal_proposals", "trend_states", "apply_trend_filter"]


class BarSourceConfig(SourceConfig):
    atr_bars: int = Field(20, ge=1)
    stop_atr: float = Field(2.0, gt=0)
    side_rule: Literal["follow", "fade"] = "follow"
    interval: Literal["1HOUR", "4HOUR"] = "1HOUR"
    trend_filter: Literal["none", "with", "against"] = "none"
    trend_tf: Literal["1HOUR", "4HOUR", "1DAY"] = "1DAY"
    trend_fast: int = Field(20, ge=2)
    trend_slow: int = Field(50, ge=3)

    @property
    def bar_hours(self) -> int:
        return TF_HOURS[self.interval]

    def _suffix(self) -> str:
        """ "_4h" for 4-hour bars, side rule, "_with1day" etc. for a trend filter. """
        iv = "" if self.interval == "1HOUR" else "_4h"
        tf = "" if self.trend_filter == "none" else f"_{self.trend_filter}{self.trend_tf.lower().replace('hour', 'h')}"
        return f"{iv}_{self.side_rule}{tf}"


def trend_states(hours: pl.DataFrame, times: pl.DataFrame, cfg: BarSourceConfig) -> pl.DataFrame:
    """ `times` (any frame with a `time` column) + `trend`: the trend state on cfg.trend_tf known at each
        time (null in the warmup). """
    tt = trend_table(resample(hours, TF_HOURS[cfg.trend_tf]), cfg.trend_fast, cfg.trend_slow)
    return times.sort("time").join_asof(tt.select("close_time", "trend").sort("close_time"), left_on="time",
                                        right_on="close_time", strategy="backward").drop("close_time")


def apply_trend_filter(hours: pl.DataFrame, props: pl.DataFrame, cfg: BarSourceConfig) -> pl.DataFrame:
    """ Keep rows (time, side, ...) whose side agrees (`with`) / disagrees (`against`) with the trend state.
        Used for the real proposals and, in a study, for the random control too. """
    if cfg.trend_filter == "none":
        return props
    want = 1 if cfg.trend_filter == "with" else -1
    return trend_states(hours, props, cfg).filter((pl.col("trend") * pl.col("side")) == want).drop("trend")


def signal_proposals(hours: pl.DataFrame, cfg: BarSourceConfig, symbol: str,
                     direction: pl.DataFrame) -> pl.DataFrame:
    """ direction: close_time, mid_close, direction (+1 / -1 / 0) per bar of cfg.interval
        -> proposals at the bars that fired, with the side rule, ATR stop and trend filter applied. """
    sign = 1 if cfg.side_rule == "follow" else -1
    atr = atr_table(hours, cfg.atr_bars, cfg.bar_hours)
    out = (
        direction.filter(pl.col("direction") != 0)
        .select(pl.col("close_time").alias("time"), "direction", "mid_close")
        .join(atr, left_on="time", right_on="close_time", how="inner")
        .with_columns((pl.col("direction") * sign).cast(pl.Int8).alias("side"))
    )
    out = apply_trend_filter(hours, out, cfg)
    return finish_proposals(
        out.select("time", "side",
                   (pl.col("mid_close") - pl.col("side") * cfg.stop_atr * pl.col("atr")).alias("stop_loss")),
        cfg, symbol,
    )


def bars_for(hours: pl.DataFrame, cfg: BarSourceConfig) -> pl.DataFrame:
    return resample(hours, cfg.bar_hours).sort("time")
