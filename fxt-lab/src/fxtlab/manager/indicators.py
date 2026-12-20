#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.indicators`: classic technical context, built from hourly bars

    b4 = resample(hours, 4)                # 4-hour bars: time (open), close_time, mid OHLC
    bd = resample(hours, 24)               # daily bars
    tr = trend_table(bd)                   # close_time, ma_dist, trend   (MA-based trend state)
    pv = pivots(b4, k=3)                   # swing highs / lows with the time each is confirmed
    sr = sr_at(pv, atr4, times, prices)    # nearest support / resistance zones around each price

**Bar boundaries.** The FX day starts at 22:00 UTC (the usual 17:00 New York close,
in winter; in summer New York closes at 21:00 UTC, so Monday's daily bar then also
holds one Sunday hour). 4-hour bars are aligned to the same day: 22, 02, 06, 10,
14, 18 UTC. Bars covering fewer than `min_hours` hourly bars of data (the Sunday
stub, holidays) are dropped. Changing these boundaries would change every
indicator, so they're module constants, not config.

**Point in time.** A resampled bar is known at its `close_time`. A swing high at
bar i is only known once the k bars after it have closed: its `confirmed` time is
the close of bar i + k, and it's invisible before that.

**Trend** (per timeframe, on mid closes): SMA fast (20) and slow (50), ATR (14).

    ma_dist   (close - SMA_slow) / ATR                         how far above / below the slow average
    trend     +1 if close > SMA_slow and SMA_fast > SMA_slow and SMA_slow rising
              -1 if all three point down; 0 otherwise           the textbook "trend state"

**Support / resistance zones.** Swing highs and lows (fractals: the bar's high is
the highest of the k bars either side) from the last `lookback` bars, merged into
zones no wider than `zone_atr` ATRs (anchored at each zone's lowest level, so zones
can't chain into one wide band). A zone's strength is the
number of swings in it (highs and lows both count: a level that was resistance
and later support is stronger). For each price: the nearest zone above and below,
distance in ATRs (capped at `cap_atr` when there is none) and strength.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import numpy as np
import polars as pl

__all__ = [
    "FX_DAY_START_HOUR", "MIN_HOURS", "resample", "atr_of", "trend_table", "pivots", "sr_at", "TF_HOURS",
]

FX_DAY_START_HOUR = 22
#: smallest number of hourly bars a resampled bar needs
MIN_HOURS: dict[int, int] = {1: 1, 4: 2, 24: 6}
TF_HOURS: dict[str, int] = {"1HOUR": 1, "4HOUR": 4, "1DAY": 24}


#!================================================================================(80)
#! bars
#!--------------------------------------------------------------------------------(80)
def resample(hours: pl.DataFrame, hours_per_bar: int) -> pl.DataFrame:
    """ time (open), close_time, mid_open/high/low/close, n_hours. 1 = the hourly bars themselves. """
    h = hours.sort("time")
    if hours_per_bar == 1:
        return h.select("time", (pl.col("time") + pl.duration(hours=1)).alias("close_time"),
                        "mid_open", "mid_high", "mid_low", "mid_close", pl.lit(1, dtype=pl.UInt32).alias("n_hours"))
    if hours_per_bar not in MIN_HOURS:
        raise ValueError(f"hours_per_bar must be one of {sorted(MIN_HOURS)}")
    every = "1d" if hours_per_bar == 24 else f"{hours_per_bar}h"
    offset = f"{FX_DAY_START_HOUR if hours_per_bar == 24 else FX_DAY_START_HOUR % hours_per_bar}h"
    return (
        h.group_by_dynamic("time", every=every, offset=offset, closed="left", label="left")
        .agg(pl.col("mid_open").first(), pl.col("mid_high").max(), pl.col("mid_low").min(),
             pl.col("mid_close").last(), pl.len().alias("n_hours"))
        .filter(pl.col("n_hours") >= MIN_HOURS[hours_per_bar])
        .with_columns((pl.col("time") + pl.duration(hours=hours_per_bar)).alias("close_time"))
        .select("time", "close_time", "mid_open", "mid_high", "mid_low", "mid_close", "n_hours")
    )


def atr_of(bars: pl.DataFrame, n: int) -> pl.Expr:
    """ Expression: rolling mean true range over n bars of `bars` (sorted by time). """
    prev = pl.col("mid_close").shift(1)
    tr = (pl.max_horizontal(pl.col("mid_high"), prev) - pl.min_horizontal(pl.col("mid_low"), prev)).fill_null(
        pl.col("mid_high") - pl.col("mid_low"))
    return tr.rolling_mean(n, min_samples=n)


#!================================================================================(80)
#! trend
#!--------------------------------------------------------------------------------(80)
def trend_table(bars: pl.DataFrame, fast: int = 20, slow: int = 50, atr_n: int = 14, slope_k: int = 5) -> pl.DataFrame:
    """ close_time, ma_dist, trend (both unsigned: + = up). Warmup rows dropped. """
    c = pl.col("mid_close")
    return (
        bars.sort("time")
        .with_columns(c.rolling_mean(fast, min_samples=fast).alias("sma_f"),
                      c.rolling_mean(slow, min_samples=slow).alias("sma_s"),
                      atr_of(bars, atr_n).alias("atr"))
        .with_columns((pl.col("sma_s") - pl.col("sma_s").shift(slope_k)).alias("slope"))
        .with_columns(
            ((c - pl.col("sma_s")) / pl.col("atr")).alias("ma_dist"),
            pl.when((c > pl.col("sma_s")) & (pl.col("sma_f") > pl.col("sma_s")) & (pl.col("slope") > 0)).then(1)
            .when((c < pl.col("sma_s")) & (pl.col("sma_f") < pl.col("sma_s")) & (pl.col("slope") < 0)).then(-1)
            .otherwise(0).cast(pl.Int8).alias("trend"),
        )
        .drop_nulls(subset=["ma_dist", "slope"])
        .select("close_time", "ma_dist", "trend")
    )


#!================================================================================(80)
#! support / resistance
#!--------------------------------------------------------------------------------(80)
def pivots(bars: pl.DataFrame, k: int = 3, atr_n: int = 14) -> pl.DataFrame:
    """ Swing highs / lows: bar_close (when the swing bar closed), confirmed (close of bar i + k:
        the first moment it's known), level, kind ("high" / "low"), atr (at confirmation). """
    b = bars.sort("time").with_columns(atr_of(bars, atr_n).alias("atr"))
    hi, lo = b["mid_high"].to_numpy(), b["mid_low"].to_numpy()
    # epoch microseconds: tz-aware datetimes don't round-trip through numpy the same way in every
    # polars build (some return objects), integers always do
    close_t = b["close_time"].dt.cast_time_unit("us").dt.epoch("us").to_numpy()
    atr = b["atr"].to_numpy()
    n = len(b)
    rows_t, rows_c, rows_l, rows_k, rows_a = [], [], [], [], []
    if n >= 2 * k + 1:
        from numpy.lib.stride_tricks import sliding_window_view as sw
        whi, wlo = sw(hi, 2 * k + 1), sw(lo, 2 * k + 1)
        mid = np.arange(k, n - k)
        is_hi = (whi[:, k] == whi.max(1)) & ((whi == whi[:, [k]]).sum(1) == 1)
        is_lo = (wlo[:, k] == wlo.min(1)) & ((wlo == wlo[:, [k]]).sum(1) == 1)
        for kind, mask, lvl in (("high", is_hi, hi), ("low", is_lo, lo)):
            idx = mid[mask]
            ok = np.isfinite(atr[idx + k])
            idx = idx[ok]
            rows_t += list(close_t[idx]); rows_c += list(close_t[idx + k]); rows_l += list(lvl[idx])
            rows_k += [kind] * len(idx); rows_a += list(atr[idx + k])
    tz = b.schema["close_time"].time_zone

    def as_time(name: str, us: list) -> pl.Series:
        s = pl.Series(name, us, dtype=pl.Int64).cast(pl.Datetime("us"))
        return s.dt.replace_time_zone(tz) if tz else s

    return pl.DataFrame([
        as_time("bar_close", rows_t), as_time("confirmed", rows_c),
        pl.Series("level", rows_l, dtype=pl.Float64), pl.Series("kind", rows_k, dtype=pl.String),
        pl.Series("atr", rows_a, dtype=pl.Float64),
    ]).sort("confirmed")


def _zones(levels: np.ndarray, width: float) -> tuple[np.ndarray, np.ndarray]:
    """ Merge levels into zones no wider than `width`: walking up the sorted levels, a level joins
        the current zone if it's within `width` of the zone's lowest level, else starts a new zone
        (anchored, so zones can't chain into one wide band). """
    if not len(levels):
        return np.empty(0), np.empty(0)
    lv = np.sort(levels)
    centers, counts = [], []
    start, acc = lv[0], [lv[0]]
    for x in lv[1:]:
        if x - start <= width:
            acc.append(x)
        else:
            centers.append(float(np.mean(acc))); counts.append(len(acc))
            start, acc = x, [x]
    centers.append(float(np.mean(acc))); counts.append(len(acc))
    return np.array(centers), np.array(counts, dtype=float)


def sr_at(pv: pl.DataFrame, bars_atr: pl.DataFrame, times: pl.Series, prices: np.ndarray, *, lookback_hours: float,
          zone_atr: float = 0.5, cap_atr: float = 10.0) -> pl.DataFrame:
    """ For each (time, price): zones from swings confirmed at or before `time` whose swing bar closed
        within `lookback_hours` before it. Returns above_atr, above_strength, below_atr, below_strength
        (distances in ATRs of the swing timeframe, known at `time`; cap_atr / 0 when there's no zone).
        `bars_atr`: close_time, atr of the swing timeframe. """
    pt = pv["confirmed"].dt.epoch("us").to_numpy()
    pb = pv["bar_close"].dt.epoch("us").to_numpy()
    pl_ = pv["level"].to_numpy()
    at, av = bars_atr["close_time"].dt.epoch("us").to_numpy(), bars_atr["atr"].to_numpy()
    tt = times.dt.epoch("us").to_numpy()
    look = int(lookback_hours * 3_600_000_000)
    out = np.full((len(tt), 4), np.nan)
    for i, (t, p) in enumerate(zip(tt, prices, strict=True)):
        j = int(np.searchsorted(at, t, side="right")) - 1
        if j < 0 or not np.isfinite(av[j]) or av[j] <= 0 or not np.isfinite(p):
            continue
        atr = av[j]
        m = int(np.searchsorted(pt, t, side="right"))
        sel = pb[:m] >= t - look
        centers, strength = _zones(pl_[:m][sel], zone_atr * atr)
        up, dn = centers > p, centers <= p
        if up.any():
            u = int(np.argmin(np.where(up, centers, np.inf)))
            out[i, 0], out[i, 1] = min((centers[u] - p) / atr, cap_atr), strength[u]
        else:
            out[i, 0], out[i, 1] = cap_atr, 0.0
        if dn.any():
            d = int(np.argmax(np.where(dn, centers, -np.inf)))
            out[i, 2], out[i, 3] = min((p - centers[d]) / atr, cap_atr), strength[d]
        else:
            out[i, 2], out[i, 3] = cap_atr, 0.0
    return pl.DataFrame({"above_atr": out[:, 0], "above_strength": out[:, 1],
                         "below_atr": out[:, 2], "below_strength": out[:, 3]})
