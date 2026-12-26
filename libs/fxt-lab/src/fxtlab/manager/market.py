#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.market`: the market data one symbol's episodes run on

    md = MarketData.load(lake, "EURJPY", years=(2020, 2021))     # 1MIN + 1HOUR bars from the lake
    md = MarketData.from_frames("EURJPY", minutes, hours)        # from frames (tests, synthetic data)
    md.atr_at(t_us, bars=20)       -> ATR (mid, price units) known at t: the last hourly close <= t
    md.atr_at(t_us, 20, bar_hours=4)  -> the same on 4-hour bars
    md.first_minute(t_us)          -> index of the first 1MIN bar opening at or after t (or None)
    md.blocked(close_hour, open_hour) -> bool per minute bar: inside the weekend window

Minute bars keep both sides: a long buys the ask and sells the bid. Times are
bar OPEN times (UTC), as everywhere in the lake; an hourly bar's values are
known at its close (open + 1h).

ATR is the rolling mean of the hourly mid true range over `bars` bars of data
(weekends and holidays don't count as bars). The true range of the first bar
after a weekend includes the weekend gap, so ATR rises a little on Mondays.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
import polars as pl

from fxtlake.paths import Lake

__all__ = [
    "MINUTE_COLUMNS", "HOUR_COLUMNS", "pip_size", "available_years", "load_bars", "hourly_from_minutes",
    "atr_table", "weekend_mask", "MarketData",
]

SIDES_OHLC = [f"{s}_{x}" for s in ("bid", "ask") for x in ("open", "high", "low", "close")]
MINUTE_COLUMNS: tuple[str, ...] = ("time", *SIDES_OHLC)
HOUR_COLUMNS: tuple[str, ...] = ("time", "mid_open", "mid_high", "mid_low", "mid_close", "bid_close", "ask_close",
                                 "spread_mean")

US_PER_MIN = 60_000_000
US_PER_HOUR = 60 * US_PER_MIN


def pip_size(symbol: str) -> float:
    """ Forex pip: 0.01 for JPY-quoted pairs, else 0.0001. """
    return 0.01 if symbol.upper().endswith("JPY") else 0.0001


#!================================================================================(80)
#! loading
#!--------------------------------------------------------------------------------(80)
def available_years(lake: Lake, symbol: str, interval: str = "1MIN", *, source: str = "dukascopy",
                    market: str = "forex") -> list[int]:
    """ Years of `symbol` present in the derived lake at `interval`. """
    return sorted({k.year for k, _p in lake.derived.scan(source=source, market=market, symbol=symbol,
                                                         interval=interval)})


def load_bars(lake: Lake, symbol: str, interval: str, years: Sequence[int] = (), *,
              columns: Sequence[str] | None = None, source: str = "dukascopy",
              market: str = "forex") -> pl.DataFrame:
    """ Derived bars for one symbol, sorted by time. `years=()` = every year in the lake. """
    yrs = sorted(int(y) for y in years) or available_years(lake, symbol, interval, source=source, market=market)
    if not yrs:
        raise FileNotFoundError(f"no {interval} bars for {symbol} in the lake")
    lf = pl.concat([
        lake.scan_lf("derived", keys=False, source=source, market=market, symbol=symbol, interval=interval, year=y)
        for y in yrs
    ], how="vertical")
    if columns:
        lf = lf.select(columns)
    return lf.sort("time").collect()


def hourly_from_minutes(minutes: pl.DataFrame) -> pl.DataFrame:
    """ Hourly bars (HOUR_COLUMNS) from bid/ask minute bars. For tests and synthetic data;
        the lake's 1HOUR bars are used for real data. Mid high/low are approximated
        by the mean of the bid and ask extremes. """
    m = minutes.sort("time").with_columns(
        ((pl.col(f"bid_{x}") + pl.col(f"ask_{x}")) / 2).alias(f"mid_{x}") for x in ("open", "high", "low", "close")
    ).with_columns((pl.col("ask_close") - pl.col("bid_close")).alias("_spread"))
    return (
        m.group_by_dynamic("time", every="1h", closed="left", label="left")
        .agg(
            pl.col("mid_open").first(), pl.col("mid_high").max(), pl.col("mid_low").min(),
            pl.col("mid_close").last(), pl.col("bid_close").last(), pl.col("ask_close").last(),
            pl.col("_spread").mean().alias("spread_mean"),
        )
        .select(HOUR_COLUMNS)
    )


#!================================================================================(80)
#! derived series
#!--------------------------------------------------------------------------------(80)
def atr_table(hours: pl.DataFrame, bars: int = 20, bar_hours: int = 1) -> pl.DataFrame:
    """ close_time, atr: rolling mean of the mid true range over `bars` bars of data, stamped at
        each bar's close. bar_hours = 1 uses the hourly bars; 4 / 24 resample them first
        (fxtlab.manager.indicators.resample: FX day from 22:00 UTC). Warmup rows are dropped. """
    if bars < 1:
        raise ValueError("bars must be >= 1")
    from .indicators import atr_of, resample
    b = resample(hours, bar_hours)
    return b.with_columns(atr_of(b, bars).alias("atr")).select("close_time", "atr").drop_nulls()


def weekend_mask(t_us: np.ndarray, close_hour: int = 20, open_hour: int = 22) -> np.ndarray:
    """ True for times from Friday `close_hour`:00 to Sunday `open_hour`:00 UTC. """
    # 1970-01-01 was a Thursday: shift so 0 = Monday 00:00
    minute_of_week = ((t_us // US_PER_MIN) + 3 * 1440) % (7 * 1440)
    lo = 4 * 1440 + close_hour * 60
    hi = 6 * 1440 + open_hour * 60
    return (minute_of_week >= lo) & (minute_of_week < hi)


#!================================================================================(80)
#! MarketData
#!--------------------------------------------------------------------------------(80)
def _us(s: pl.Series) -> np.ndarray:
    return s.dt.cast_time_unit("us").dt.epoch("us").to_numpy()


@dataclass
class MarketData:
    """ One symbol's bid/ask minute bars as numpy arrays, plus hourly bars for ATR. """
    symbol: str
    minutes: pl.DataFrame = field(repr=False)
    hours: pl.DataFrame = field(repr=False)

    def __post_init__(self) -> None:
        self.symbol = self.symbol.upper()
        miss = [c for c in MINUTE_COLUMNS if c not in self.minutes.columns]
        if miss:
            raise ValueError(f"minute bars missing {miss}")
        miss = [c for c in HOUR_COLUMNS if c not in self.hours.columns and c != "spread_mean"]
        if miss:
            raise ValueError(f"hour bars missing {miss}")
        self.minutes = self.minutes.select(MINUTE_COLUMNS).sort("time")
        self.hours = self.hours.sort("time")
        self.pip = pip_size(self.symbol)
        self.t = _us(self.minutes["time"])
        if len(self.t) > 1 and not (np.diff(self.t) > 0).all():
            raise ValueError("minute bar times must be unique")
        for c in SIDES_OHLC:
            setattr(self, c, self.minutes[c].to_numpy().astype(np.float64))
        self._atr: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}
        self._blocked: dict[tuple[int, int], np.ndarray] = {}

    #!-- constructors
    @classmethod
    def from_frames(cls, symbol: str, minutes: pl.DataFrame, hours: pl.DataFrame | None = None) -> MarketData:
        return cls(symbol, minutes, hours if hours is not None else hourly_from_minutes(minutes))

    @classmethod
    def load(cls, lake: Lake, symbol: str, years: Sequence[int] = (), *, source: str = "dukascopy",
             market: str = "forex") -> MarketData:
        """ 1MIN and 1HOUR bars for `years` (() = every year with 1MIN bars). An episode that
            runs past the last loaded minute ends as `end_of_data`. """
        yrs = tuple(years) or tuple(available_years(lake, symbol, "1MIN", source=source, market=market))
        minutes = load_bars(lake, symbol, "1MIN", yrs, columns=MINUTE_COLUMNS, source=source, market=market)
        hours = load_bars(lake, symbol, "1HOUR", yrs, columns=HOUR_COLUMNS, source=source, market=market)
        return cls(symbol, minutes, hours)

    #!-- lookups
    def __len__(self) -> int:
        return len(self.t)

    def atr_series(self, bars: int, bar_hours: int = 1) -> tuple[np.ndarray, np.ndarray]:
        key = (bars, bar_hours)
        if key not in self._atr:
            a = atr_table(self.hours, bars, bar_hours)
            self._atr[key] = (_us(a["close_time"]), a["atr"].to_numpy())
        return self._atr[key]

    def atr_at(self, t_us: int, bars: int = 20, bar_hours: int = 1) -> float:
        """ ATR known at t: from the last bar (of `bar_hours` hours) that closed at or before t. NaN if none. """
        ct, a = self.atr_series(bars, bar_hours)
        i = int(np.searchsorted(ct, t_us, side="right")) - 1
        return float(a[i]) if i >= 0 else float("nan")

    def first_minute(self, t_us: int) -> int | None:
        i = int(np.searchsorted(self.t, t_us, side="left"))
        return i if i < len(self.t) else None

    def blocked(self, close_hour: int = 20, open_hour: int = 22) -> np.ndarray:
        key = (close_hour, open_hour)
        if key not in self._blocked:
            self._blocked[key] = weekend_mask(self.t, close_hour, open_hour)
        return self._blocked[key]

    @property
    def years(self) -> list[int]:
        return sorted(self.minutes["time"].dt.year().unique().to_list())
