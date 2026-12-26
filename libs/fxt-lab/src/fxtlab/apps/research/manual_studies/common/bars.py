#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual_studies`: bars

    bars = load_minute_bars(lake, "GBPJPY", years=(2022, 2023))
    bars.columns -> time, open, high, low, close, spread      (mid prices; spread = bar mean, price units)
    atr = daily_atr(bars, days=14)
    atr.columns  -> date, atr                                 (atr for `date` uses days strictly before it)
    pip_size("GBPJPY") -> 0.01

`time` is the bar open (UTC), as everywhere in the lake.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Sequence

import polars as pl

from fxtlake.paths import Lake
from fxtlab.research.aggregators.moves import pip_size

__all__ = ["MID", "load_minute_bars", "daily_atr", "available_years", "pip_size"]

#: lake column -> short name used in the group
MID: dict[str, str] = {
    "mid_open": "open", "mid_high": "high", "mid_low": "low", "mid_close": "close", "spread_mean": "spread",
}


def available_years(lake: Lake, symbol: str, interval: str = "1MIN", *, source: str = "dukascopy",
                    market: str = "forex") -> list[int]:
    """ Years of `symbol` present in the derived lake at `interval`. """
    return sorted({k.year for k, _p in lake.derived.scan(source=source, market=market, symbol=symbol,
                                                         interval=interval)})


def load_minute_bars(
    lake: Lake,
    symbol: str,
    years: Sequence[int] = (),
    *,
    interval: str = "1MIN",
    source: str = "dukascopy",
    market: str = "forex",
) -> pl.DataFrame:
    """ Mid OHLC + mean spread for one symbol (sorted by time). `years=()` = every year in the lake. """
    from fxtlab.apps.research.examples.common.lake import LakeSelection

    yrs = tuple(sorted(int(y) for y in years)) or tuple(available_years(lake, symbol, interval,
                                                                        source=source, market=market))
    sel = LakeSelection(layer="derived", source=source, market=market, symbols=(symbol,),
                        interval=interval, years=yrs)
    return (
        sel.scan(lake, keys=False)
        .select("time", *MID)
        .rename(MID)
        .sort("time")
        .collect()
    )


def daily_atr(bars: pl.DataFrame, days: int = 14, min_bars: int = 600) -> pl.DataFrame:
    """ Mean daily high-low range over the previous `days` UTC days (causal: excludes `date` itself).

        Days with fewer than `min_bars` bars (Sunday opens, holidays, gaps) are
        skipped, so a thin day doesn't drag the scale down. Bars may be any
        interval; `min_bars` is in bars of that interval.
    """
    daily = (
        bars.group_by(pl.col("time").dt.date().alias("date"))
        .agg((pl.col("high").max() - pl.col("low").min()).alias("range"), pl.len().alias("n"))
        .filter(pl.col("n") >= min_bars)
        .sort("date")
        .with_columns(pl.col("range").rolling_mean(days).shift(1).alias("atr"))
    )
    return daily.select("date", "atr").drop_nulls()
