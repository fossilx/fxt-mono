#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.labelers.triple_barrier.touch`

The side-agnostic part of the triple barrier: where the barriers are and which
one price touched first. Ported from v1's `TripleBarrierLabeler` (research_v1, removed)
(same math, same tie and gap rules). Pure functions; usable from notebooks.

    vol_t      EWMA vol of hourly log returns INCLUDING the event bar (closed by t0)
    upper      price_t0 · exp(+k       · √N · vol_t)
    lower      price_t0 · exp(−k_lower · √N · vol_t)          k_lower = k when None
    vertical   close time of the hourly bar N bars of data after the event bar
    scan       scan bars (1MIN, or hourly) opening in [t0, vertical): first with
               high ≥ upper or low ≤ lower

- both barriers in one scan bar: open → close direction decides
- the touching bar opens past the barrier (a gap): exit at that open, else at the barrier
- no touch: `vertical`, exit at the last scanned bar's close

Insufficient rows (no barriers or no scan bars) keep `touch = insufficient_data`
and a `reason`: `no_vol` (vol warmup, or the event's bar isn't in the hourly
bars), `end_of_data` (fewer than N bars after the event), `no_scan_bars`.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import math
from datetime import timedelta

import numpy as np
import polars as pl

from fxtlab.research.components.samplers.base import close_times
from fxtlab.research.components.samplers.cusum import ewma_vol

__all__ = ["TOUCHES", "barrier_bands", "event_barriers", "first_touches"]

TOUCHES = ("upper", "lower", "vertical", "insufficient_data")
SCAN_COLUMNS = ("time", "mid_open", "mid_high", "mid_low", "mid_close")


def barrier_bands(hourly: pl.DataFrame, *, price: str, width: timedelta, k: float, k_lower: float | None,
                  vertical_bars: int, vol_span: int, vol_warmup: int, vol_floor: float) -> pl.DataFrame:
    """ Barriers for an entry at *every* bar close: t, vol, upper, lower. """
    df = close_times(hourly, width)
    df = df.with_columns(ewma_vol(df, price=price, span=vol_span, warmup=vol_warmup, floor=vol_floor))
    root_n = math.sqrt(vertical_bars)
    half_up = k * root_n * pl.col("vol")
    half_lo = (k if k_lower is None else k_lower) * root_n * pl.col("vol")
    return df.select("t", "vol",
                     (pl.col(price) * half_up.exp()).alias("upper"),
                     (pl.col(price) * (-half_lo).exp()).alias("lower"))


def event_barriers(events: pl.DataFrame, bands: pl.DataFrame, vertical_bars: int) -> pl.DataFrame:
    """ event_id + vol, upper, lower, vertical_time per event (nulls where not placeable). """
    closes = bands["t"]
    idx = closes.search_sorted(events["t0"])                  # the event bar's position
    vertical = [closes[i] if i < len(closes) else None for i in (idx + vertical_bars).to_list()]
    return (
        events.select("event_id", "t0")
        .join(bands.rename({"t": "t0"}), on="t0", how="left")
        .with_columns(pl.Series("vertical_time", vertical, dtype=closes.dtype))
        .drop("t0")
    )


def first_touches(events: pl.DataFrame, barriers: pl.DataFrame, scan: pl.DataFrame) -> pl.DataFrame:
    """ events (event_id, t0, direction, price_t0) + barriers -> touches:
        event_id, t0, direction, price_t0, vol, upper, lower, vertical_time,
        touch, t1, exit_price, reason, ret (unsided log return), hours_to_exit. """
    scan = scan.sort("time")
    t = scan["time"].dt.replace_time_zone(None).to_numpy()
    o, h, lo_, c = (scan[col].to_numpy() for col in ("mid_open", "mid_high", "mid_low", "mid_close"))

    df = events.select("event_id", "t0", "direction", "price_t0").join(barriers, on="event_id", how="left")
    touch, t1s, exits, reasons = [], [], [], []
    for ev in df.iter_rows(named=True):
        tch, t1, px, why = _first_touch(ev, t, o, h, lo_, c)
        touch.append(tch)
        t1s.append(t1)
        exits.append(px)
        reasons.append(why)

    out = df.with_columns(
        pl.Series("touch", touch, dtype=pl.String),
        pl.Series("t1", t1s, dtype=df.schema["t0"]),
        pl.Series("exit_price", exits, dtype=pl.Float64),
        pl.Series("reason", reasons, dtype=pl.String),
    )
    return out.with_columns(
        (pl.col("exit_price") / pl.col("price_t0")).log().alias("ret"),
        ((pl.col("t1") - pl.col("t0")).dt.total_minutes() / 60).alias("hours_to_exit"),
    )


def _first_touch(ev, t, o, h, low, c):
    up, lo, t0, vt = ev["upper"], ev["lower"], ev["t0"], ev["vertical_time"]
    if up is None:
        return ("insufficient_data", None, None, "no_vol")
    if vt is None:
        return ("insufficient_data", None, None, "end_of_data")
    i0 = np.searchsorted(t, np.datetime64(t0.replace(tzinfo=None)), "left")
    i1 = np.searchsorted(t, np.datetime64(vt.replace(tzinfo=None)), "left")
    if i1 <= i0:
        return ("insufficient_data", None, None, "no_scan_bars")
    hit_up, hit_lo = h[i0:i1] >= up, low[i0:i1] <= lo
    hit = hit_up | hit_lo
    if not hit.any():
        return ("vertical", vt, float(c[i1 - 1]), None)
    j = int(np.argmax(hit))
    k = i0 + j
    if hit_up[j] and hit_lo[j]:                         # both in one bar: open -> close direction
        touch = "upper" if c[k] >= o[k] else "lower"
    else:
        touch = "upper" if hit_up[j] else "lower"
    level = up if touch == "upper" else lo
    gapped = o[k] >= up if touch == "upper" else o[k] <= lo
    t1 = t[k].astype("datetime64[us]").item().replace(tzinfo=t0.tzinfo)
    return (touch, t1, float(o[k]) if gapped else level, None)
#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
