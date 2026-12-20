#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.features`: what the market looked like when a proposal arrived

    bars = bar_features(hours)                 # one row per hourly bar, stamped at its close
    X    = entry_features(hours, proposals)    # proposal_id + ENTRY_FEATURES (side-aligned)

Every value is known at the bar's close (open + 1h) and uses only that bar and
earlier ones; proposals get the last bar that closed at or before their time.
Windows count bars of data (weekends and holidays don't count). One-bar returns
across a gap longer than `max_gap_hours` are left out of volatility.

    name                 definition (h = bars)
    ret_{1,4,24,120}_z   log(close / close h bars ago) / (vol_120 x sqrt(h))
    vol_ratio            vol_24 / vol_120
    atr_bp               ATR(20) / close, in bp: how wide moves are in price terms
    atr_ratio            ATR(20) / ATR(120)
    range_pos_{24,120}   (close - lowest low) / (highest high - lowest low) - 0.5, in [-0.5, 0.5]
    trend_eff_24         log(close / close 24 ago) / sum |1-bar log returns|, in [-1, 1]
    spread_ratio         spread_mean / its 120-bar mean (1 if the bars have no spread)
    hour_sin, hour_cos   UTC hour of the close, on a circle
    dow                  weekday of the close (1 = Monday)

**Side alignment.** Signed features (returns, range position, trend efficiency) are
multiplied by the proposal's side, so "+" always means "price already moved the way
the trade bets". `side` itself is a feature too, so a model can still treat longs
and shorts differently.

Context features (`context_features`, config `ContextConfig`): classic chart reading
from `fxtlab.manager.indicators`, all side-aligned and known at the proposal time.

    trend_{1h,4h,1d}     +1 trend in the trade's direction, -1 against it, 0 neither (MA 20/50 + slope)
    ma_dist_{1h,4h,1d}   distance from the 50-bar average in ATRs, + = on the trade's side of it
    room_atr             distance to the nearest support/resistance zone *ahead* of the trade
                         (resistance above a long, support below a short), in ATRs of the zone timeframe
    room_strength        how many swings make up that zone (0 = none within the lookback)
    back_atr             distance to the nearest zone *behind* the trade (support under a long);
                         after a breakout this is usually the level just broken
    back_strength        its swing count
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import polars as pl

from pydantic import BaseModel, ConfigDict, Field

from fxtlake.core.hashing import content_hash

from .indicators import TF_HOURS, atr_of, pivots, resample, sr_at, trend_table
from .market import atr_table

__all__ = [
    "BAR_FEATURES", "SIGNED", "ENTRY_FEATURES", "bar_features", "entry_features", "ContextConfig",
    "CONTEXT_FEATURES", "context_features",
]

RET_H = (1, 4, 24, 120)
SIGNED: tuple[str, ...] = (*(f"ret_{h}_z" for h in RET_H), "range_pos_24", "range_pos_120", "trend_eff_24")
BAR_FEATURES: tuple[str, ...] = (*SIGNED, "vol_ratio", "atr_bp", "atr_ratio", "spread_ratio", "hour_sin", "hour_cos",
                                 "dow")
ENTRY_FEATURES: tuple[str, ...] = (*BAR_FEATURES, "side", "minutes_to_weekend")


def bar_features(hours: pl.DataFrame, max_gap_hours: float = 3.0) -> pl.DataFrame:
    """ close_time + BAR_FEATURES for every hourly bar (warmup rows dropped). """
    h = hours.sort("time")
    lc = pl.col("mid_close").log()
    gap = (pl.col("time").diff().dt.total_minutes() / 60) > max_gap_hours
    r1 = pl.when(gap).then(None).otherwise(lc.diff())
    has_spread = "spread_mean" in h.columns
    a20, a120 = atr_table(h, 20), atr_table(h, 120).rename({"atr": "atr120"})
    df = (
        h.with_columns(r1.alias("r1"), (pl.col("time") + pl.duration(hours=1)).alias("close_time"))
        .with_columns(
            pl.col("r1").rolling_std(120, min_samples=100).alias("vol120"),
            pl.col("r1").rolling_std(24, min_samples=20).alias("vol24"),
            pl.col("r1").abs().rolling_sum(24, min_samples=20).alias("abs24"),
            *(pl.col(f"mid_{x}").rolling_max(n).alias(f"hi{n}") for x, n in (("high", 24), ("high", 120))),
            *(pl.col(f"mid_{x}").rolling_min(n).alias(f"lo{n}") for x, n in (("low", 24), ("low", 120))),
            (pl.col("spread_mean") / pl.col("spread_mean").rolling_mean(120, min_samples=100)
             if has_spread else pl.lit(1.0)).alias("spread_ratio"),
        )
        .join(a20, on="close_time", how="left").join(a120, on="close_time", how="left")
        .with_columns(
            *(((lc - lc.shift(n)) / (pl.col("vol120") * n ** 0.5)).alias(f"ret_{n}_z") for n in RET_H),
            (pl.col("vol24") / pl.col("vol120")).alias("vol_ratio"),
            (pl.col("atr") / pl.col("mid_close") * 1e4).alias("atr_bp"),
            (pl.col("atr") / pl.col("atr120")).alias("atr_ratio"),
            ((pl.col("mid_close") - pl.col("lo24")) / (pl.col("hi24") - pl.col("lo24")) - 0.5).alias("range_pos_24"),
            ((pl.col("mid_close") - pl.col("lo120")) / (pl.col("hi120") - pl.col("lo120")) - 0.5).alias("range_pos_120"),
            ((lc - lc.shift(24)) / pl.col("abs24")).alias("trend_eff_24"),
            (pl.col("close_time").dt.hour() * (2 * 3.141592653589793 / 24)).sin().alias("hour_sin"),
            (pl.col("close_time").dt.hour() * (2 * 3.141592653589793 / 24)).cos().alias("hour_cos"),
            pl.col("close_time").dt.weekday().cast(pl.Float64).alias("dow"),
        )
    )
    out = df.select("close_time", *BAR_FEATURES)
    return out.filter(pl.all_horizontal(pl.col(c).is_finite() for c in BAR_FEATURES))


def entry_features(hours: pl.DataFrame, proposals: pl.DataFrame, *, weekend_close_hour: int = 20,
                   tolerance_hours: float = 1.0) -> pl.DataFrame:
    """ proposal_id + ENTRY_FEATURES. Signed features are side-aligned. Proposals with no bar
        close within `tolerance_hours` before them (warmup, gaps) get no row. """
    bars = bar_features(hours)
    p = proposals.select("proposal_id", "time", "side").sort("time")
    j = p.join_asof(bars.sort("close_time"), left_on="time", right_on="close_time", strategy="backward",
                    tolerance=f"{int(tolerance_hours * 60)}m")
    mow = ((pl.col("time").dt.weekday() - 1) * 1440 + pl.col("time").dt.hour() * 60 + pl.col("time").dt.minute())
    fri = 4 * 1440 + weekend_close_hour * 60
    return (
        j.drop_nulls(subset=list(BAR_FEATURES))
        .with_columns(
            *(pl.col(c) * pl.col("side") for c in SIGNED),
            pl.col("side").cast(pl.Float64),
            pl.when(mow < fri).then(fri - mow).otherwise(0).cast(pl.Float64).alias("minutes_to_weekend"),
        )
        .select("proposal_id", *ENTRY_FEATURES)
    )


#!================================================================================(80)
#! context features
#!--------------------------------------------------------------------------------(80)
TREND_TFS: tuple[str, ...] = ("1HOUR", "4HOUR", "1DAY")
_TF_TAG = {"1HOUR": "1h", "4HOUR": "4h", "1DAY": "1d"}
CONTEXT_FEATURES: tuple[str, ...] = (
    *(f"trend_{_TF_TAG[t]}" for t in TREND_TFS), *(f"ma_dist_{_TF_TAG[t]}" for t in TREND_TFS),
    "room_atr", "room_strength", "back_atr", "back_strength",
)


class ContextConfig(BaseModel):
    """ Parameters of the context features: textbook defaults, fixed before use. """
    model_config = ConfigDict(frozen=True, extra="forbid")
    ma_fast: int = Field(20, ge=2)
    ma_slow: int = Field(50, ge=3)
    atr_n: int = Field(14, ge=2)
    slope_k: int = Field(5, ge=1)
    sr_tf: str = "4HOUR"
    pivot_k: int = Field(3, ge=1)
    #: swings from this many bars of the S/R timeframe back (180 x 4h = 30 trading days)
    sr_lookback_bars: int = Field(180, ge=10)
    zone_atr: float = Field(0.5, gt=0)
    cap_atr: float = Field(10.0, gt=0)

    @property
    def hash(self) -> str:
        return content_hash("manager/ContextConfig@1", self.model_dump(mode="json"))


def context_features(hours: pl.DataFrame, proposals: pl.DataFrame, cfg: ContextConfig | None = None) -> pl.DataFrame:
    """ proposal_id + CONTEXT_FEATURES (side-aligned). Proposals before the warmup of any part get no row. """
    cfg = cfg or ContextConfig()
    if cfg.sr_tf not in TF_HOURS:
        raise ValueError(f"sr_tf must be one of {sorted(TF_HOURS)}")
    p = proposals.select("proposal_id", "time", "side").sort("time")
    out = p
    for tf in TREND_TFS:
        tag = _TF_TAG[tf]
        tt = trend_table(resample(hours, TF_HOURS[tf]), cfg.ma_fast, cfg.ma_slow, cfg.atr_n, cfg.slope_k)
        out = out.join_asof(tt.rename({"ma_dist": f"ma_dist_{tag}", "trend": f"trend_{tag}"}).sort("close_time"),
                            left_on="time", right_on="close_time", strategy="backward").drop("close_time")
    # price at the proposal: the close of the last hourly bar at or before it
    px = hours.sort("time").select((pl.col("time") + pl.duration(hours=1)).alias("close_time"), "mid_close")
    out = out.join_asof(px, left_on="time", right_on="close_time", strategy="backward").drop("close_time")
    sb = resample(hours, TF_HOURS[cfg.sr_tf])
    pv = pivots(sb, cfg.pivot_k, cfg.atr_n)
    sb_atr = sb.sort("time").with_columns(atr_of(sb, cfg.atr_n).alias("atr")).select("close_time", "atr").drop_nulls()
    sr = sr_at(pv, sb_atr, out["time"], out["mid_close"].to_numpy(),
               lookback_hours=cfg.sr_lookback_bars * TF_HOURS[cfg.sr_tf], zone_atr=cfg.zone_atr, cap_atr=cfg.cap_atr)
    out = pl.concat([out, sr], how="horizontal")
    long = pl.col("side") > 0
    return (
        out.with_columns(
            *(pl.col(f"trend_{_TF_TAG[t]}") * pl.col("side") for t in TREND_TFS),
            *(pl.col(f"ma_dist_{_TF_TAG[t]}") * pl.col("side") for t in TREND_TFS),
            pl.when(long).then(pl.col("above_atr")).otherwise(pl.col("below_atr")).alias("room_atr"),
            pl.when(long).then(pl.col("above_strength")).otherwise(pl.col("below_strength")).alias("room_strength"),
            pl.when(long).then(pl.col("below_atr")).otherwise(pl.col("above_atr")).alias("back_atr"),
            pl.when(long).then(pl.col("below_strength")).otherwise(pl.col("above_strength")).alias("back_strength"),
        )
        .with_columns(pl.col(c).cast(pl.Float64) for c in CONTEXT_FEATURES)
        .drop_nulls(subset=list(CONTEXT_FEATURES))
        .filter(pl.all_horizontal(pl.col(c).is_finite() for c in CONTEXT_FEATURES))
        .select("proposal_id", *CONTEXT_FEATURES)
    )
