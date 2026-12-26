#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.features.baseline`

feature_group/baseline@1: returns, vol, spread, tick activity and calendar at
each bar close. Definitions follow the ML pipeline spec v3 §4.1, with window
sizes in **bars of data** (suffix `b`: `ret_24b` on hourly bars = 24 hours of
trading). Every value uses only the bar it's stamped at and earlier ones.

    ret_{h}b                 log(close / close h bars earlier)      (a weekend counts as one bar)
    ret_{h}b_z               ret_{h}b / (vol_{long}b · √h)          comparable across regimes and pairs
    vol_{w}b                 std (ddof 1) of 1-bar log returns over w bars; returns spanning more
                             than max_gap_hours (weekends, holidays) are left out
    vol_ratio_{s}b_{l}b      vol_{s}b / vol_{l}b
    spread_bp_{s}b           mean spread_mean over s bars, in bp of mid_close
    spread_ratio_{s}b_{l}b   mean spread over s bars / over l bars
    tick_ratio_{s}b_{l}b     mean tick_count over s bars / over l bars (density varies by year)
    hour_utc, dow_utc        hour 0–23 and weekday 1 (Mon) … 7 (Sun) of bar_time

Rolling windows need `min_coverage` of their values present; until then the
feature is absent (warmup). Signed: the returns.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import math

import polars as pl
from pydantic import Field, model_validator

from fxtlab.research.core import Inputs, component

from .base import FeatureGroupConfig, FeatureSpec

__all__ = ["BaselineFeatures"]


@component(kind="feature_group", name="baseline", version=1)
class BaselineFeatures(FeatureGroupConfig):
    """ Returns, vol-normalised returns, vol, spread, tick activity and calendar at each bar close. """

    price: str = Field("mid_close", description="bar column used as the price")
    ret_horizons: tuple[int, ...] = Field((1, 4, 24, 120), description="return horizons, bars")
    short: int = Field(24, ge=2, description="short window, bars")
    long: int = Field(120, ge=3, description="long window, bars (also normalises returns)")
    max_gap_hours: float = Field(3.0, gt=0, description="1-bar returns spanning more are left out of vol")
    min_coverage: float = Field(0.9, gt=0, le=1, description="share of a window that must be present")
    calendar: bool = Field(True, description="include hour_utc and dow_utc")

    @model_validator(mode="after")
    def _windows(self) -> BaselineFeatures:
        if self.short >= self.long:
            raise ValueError("short must be smaller than long")
        h = self.ret_horizons
        if not h or any(x < 1 for x in h) or list(h) != sorted(set(h)):
            raise ValueError("ret_horizons: positive, unique, ascending")
        return self

    def bar_columns(self) -> tuple[str, ...]:
        return ("time", self.price, "spread_mean", "tick_count")

    def specs(self) -> tuple[FeatureSpec, ...]:
        s, lg = self.short, self.long
        out = []
        for h in self.ret_horizons:
            out.append(FeatureSpec(name=f"ret_{h}b", signed=True, description=f"log return over {h} bars"))
            out.append(FeatureSpec(name=f"ret_{h}b_z", signed=True,
                                   description=f"ret_{h}b / (vol_{lg}b · √{h})"))
        out += [
            FeatureSpec(name=f"vol_{s}b", description=f"std of 1-bar log returns over {s} bars"),
            FeatureSpec(name=f"vol_{lg}b", description=f"std of 1-bar log returns over {lg} bars"),
            FeatureSpec(name=f"vol_ratio_{s}b_{lg}b", description=f"vol_{s}b / vol_{lg}b"),
            FeatureSpec(name=f"spread_bp_{s}b", description=f"mean spread over {s} bars, bp of price"),
            FeatureSpec(name=f"spread_ratio_{s}b_{lg}b", description=f"mean spread {s} bars / {lg} bars"),
            FeatureSpec(name=f"tick_ratio_{s}b_{lg}b", description=f"mean tick count {s} bars / {lg} bars"),
        ]
        if self.calendar:
            out += [FeatureSpec(name="hour_utc", dtype="int", description="hour of bar_time, UTC"),
                    FeatureSpec(name="dow_utc", dtype="int", description="weekday of bar_time, 1=Mon")]
        return tuple(out)

    def min_samples(self, window: int) -> int:
        return max(1, math.ceil(self.min_coverage * window))


@BaselineFeatures.implementation
def compute(inputs: Inputs, cfg: BaselineFeatures) -> pl.DataFrame:
    bars = cfg.bars(inputs)
    s, lg = cfg.short, cfg.long
    p = pl.col(cfg.price)
    gap = pl.col("bar_time").diff() > pl.duration(seconds=cfg.max_gap_hours * 3600)
    r1_vol = pl.when(gap).then(None).otherwise(p.log().diff())

    def roll_std(expr: pl.Expr, w: int) -> pl.Expr:
        return expr.rolling_std(window_size=w, min_samples=cfg.min_samples(w), ddof=1)

    def roll_mean(expr: pl.Expr, w: int) -> pl.Expr:
        return expr.rolling_mean(window_size=w, min_samples=cfg.min_samples(w))

    df = bars.with_columns(roll_std(r1_vol, s).alias(f"vol_{s}b"), roll_std(r1_vol, lg).alias(f"vol_{lg}b"))
    exprs: list[pl.Expr] = []
    for h in cfg.ret_horizons:
        ret = (p / p.shift(h)).log()
        exprs += [ret.alias(f"ret_{h}b"), (ret / (pl.col(f"vol_{lg}b") * math.sqrt(h))).alias(f"ret_{h}b_z")]
    spread = pl.col("spread_mean").cast(pl.Float64)
    ticks = pl.col("tick_count").cast(pl.Float64)
    exprs += [
        pl.col(f"vol_{s}b"),
        pl.col(f"vol_{lg}b"),
        (pl.col(f"vol_{s}b") / pl.col(f"vol_{lg}b")).alias(f"vol_ratio_{s}b_{lg}b"),
        (roll_mean(spread / p, s) * 1e4).alias(f"spread_bp_{s}b"),
        (roll_mean(spread, s) / roll_mean(spread, lg)).alias(f"spread_ratio_{s}b_{lg}b"),
        (roll_mean(ticks, s) / roll_mean(ticks, lg)).alias(f"tick_ratio_{s}b_{lg}b"),
    ]
    if cfg.calendar:
        exprs += [pl.col("bar_time").dt.hour().cast(pl.Int64).alias("hour_utc"),
                  pl.col("bar_time").dt.weekday().cast(pl.Int64).alias("dow_utc")]
    return df.select("bar_time", *exprs)



