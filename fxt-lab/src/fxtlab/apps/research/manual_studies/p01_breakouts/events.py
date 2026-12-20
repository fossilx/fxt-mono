#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual_studies/p01_breakouts: the event table

    bars = load_data(lake, cfg)                  # {symbol: minute bars} for cfg.all_symbols
    ev = build_events(bars, cfg)                 # EventSet(frame, paths, offsets, dropped)

One row of `ev.frame` per (symbol, local day). t0 is the open; `entry` is the
open price of the bar starting at t0. Units: pre-window features are in ATR
units (the mean daily range of the previous `atr_days` days), outcomes in pips.

    id          symbol, date (local), year, t0 (UTC), entry, pip, atr_pips, spread_pips
    pre (w in pre_windows; bars in [t0 - w, t0))
                ret_{w}     (close before t0 - open at t0 - w) / atr
                range_{w}   (high - low) / atr
                rv_{w}      sqrt(sum of squared 1-bar close changes) / atr    realized vol
                pos_{w}     where the last close sits in the window's range, 0 = low, 1 = high
                box_hi, box_lo, box_pips, box_atr      the box = the last `box_minutes` before t0
    cross       x_{SYM}_ret_{w}, x_{SYM}_range_{w}     the same pre-window for every other symbol
    post (h in horizons; bars in [t0, t0 + h))
                fwd_{h}_pips   close at t0 + h - entry          fwd_{h}  the same in ATR units
                mfe_{h}, mae_{h}  best / worst excursion from entry (pips, mae <= 0)
                up_{X}_min, dn_{X}_min   minutes until +X / -X pips was first touched (null: not within
                                         the longest horizon)
                first_{X}      +1 the up level was touched first, -1 down first, 0 neither or same bar
    box break (within the longest horizon H)
                brk_side       +1 broke above box_hi first, -1 below box_lo first, 0 neither / same bar
                brk_min        minutes from t0 to the break
                brk_follow_pips   close at t0 + H beyond the break level, signed by brk_side
                brk_mfe_pips, brk_mae_pips   best / worst move beyond the level after the break

`paths` holds, per row, the price at each minute offset in `offsets` (from
-max(pre_windows) to +max(horizons)) minus entry, in pips: the per-minute
picture behind the averages.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import polars as pl

from fxtlake.paths import Lake

from ..common.bars import daily_atr, load_minute_bars, pip_size
from ..common.sessions import event_times
from .config import BreakoutConfig

__all__ = ["EventSet", "load_data", "build_events", "pre_columns", "outcome_columns"]

_MIN = 60_000_000  # microseconds


@dataclass
class EventSet:
    frame: pl.DataFrame
    #: (rows, offsets) float32, pips from entry; row order matches `frame`
    paths: np.ndarray | None
    offsets: np.ndarray
    #: events dropped per symbol and reason
    dropped: dict[str, dict[str, int]] = field(default_factory=dict)


def load_data(lake: Lake, cfg: BreakoutConfig) -> dict[str, pl.DataFrame]:
    """ Minute bars for every symbol in the config (missing symbols are skipped with a warning). """
    out: dict[str, pl.DataFrame] = {}
    for sym in cfg.all_symbols:
        try:
            df = load_minute_bars(lake, sym, cfg.years, interval=cfg.interval, source=cfg.source, market=cfg.market)
        except Exception as e:  # a missing cross pair shouldn't stop the study
            if sym in cfg.symbols:
                raise
            print(f"[breakouts] skipping cross symbol {sym}: {e}")
            continue
        if df.height:
            out[sym] = df
    return out


def pre_columns(cfg: BreakoutConfig) -> list[str]:
    return [f"{k}_{w}" for w in cfg.pre_windows for k in ("ret", "range", "rv", "pos")]


def outcome_columns(cfg: BreakoutConfig) -> list[str]:
    cols = [f"fwd_{h}_pips" for h in cfg.horizons] + [f"fwd_{h}" for h in cfg.horizons]
    cols += [f"{k}_{h}" for h in cfg.horizons for k in ("mfe", "mae")]
    cols += [f"{k}_{x:g}_min" for x in cfg.hit_pips for k in ("up", "dn")] + [f"first_{x:g}" for x in cfg.hit_pips]
    return cols + ["brk_side", "brk_min", "brk_follow_pips", "brk_mfe_pips", "brk_mae_pips"]


#!================================================================================(80)
#! one symbol
#!--------------------------------------------------------------------------------(80)
def _bar_minutes(t: np.ndarray) -> float:
    d = np.diff(t[: min(len(t), 5000)])
    return float(np.median(d[d > 0]) / _MIN) if len(d) else 1.0


def _window(t, t0, minutes):
    """ [j, i0) = bars whose open is in [t0 - minutes, t0). """
    return int(np.searchsorted(t, t0 - minutes * _MIN, "left"))


def _symbol_events(bars: pl.DataFrame, events: pl.DataFrame, cfg: BreakoutConfig, symbol: str,
                   *, outcomes: bool) -> tuple[pl.DataFrame, np.ndarray | None, np.ndarray, dict[str, int]]:
    t = bars["time"].dt.cast_time_unit("us").cast(pl.Int64).to_numpy()
    o, h, l, c = (bars[k].to_numpy().astype(float) for k in ("open", "high", "low", "close"))
    spr = bars["spread"].to_numpy().astype(float) if "spread" in bars.columns else np.zeros(len(t))
    pip = pip_size(symbol)
    bar_min = _bar_minutes(t)

    atr = daily_atr(bars, cfg.atr_days, min_bars=int(0.5 * 1440 / bar_min))
    ev = (events.with_columns(pl.col("t0").dt.date().alias("_d")).sort("_d")
          .join_asof(atr, left_on="_d", right_on="date", strategy="backward", suffix="_atr")
          .drop("_d", "date_atr", strict=False).sort("t0"))

    pre_max = max(max(cfg.pre_windows), cfg.box_minutes)
    H = cfg.max_horizon
    offsets = np.arange(-max(cfg.pre_windows), H + 1)
    rows: list[dict] = []
    paths: list[np.ndarray] = []
    dropped = {"no_t0_bar": 0, "no_atr": 0, "pre_coverage": 0, "post_coverage": 0}

    for d, t0_dt, a in ev.select("date", "t0", "atr").iter_rows():
        t0 = int(t0_dt.timestamp() * 1_000_000)
        i0 = int(np.searchsorted(t, t0, "left"))
        if i0 >= len(t) or i0 == 0 or t[i0] - t0 >= 2 * _MIN:
            dropped["no_t0_bar"] += 1
            continue
        if a is None or not np.isfinite(a) or a <= 0:
            dropped["no_atr"] += 1
            continue
        j_all = _window(t, t0, pre_max)
        if (i0 - j_all) * bar_min < cfg.min_coverage * pre_max:
            dropped["pre_coverage"] += 1
            continue
        entry = o[i0]
        row: dict = {"symbol": symbol, "date": d, "year": d.year, "t0": t0_dt, "entry": entry, "pip": pip,
                     "atr_pips": a / pip,
                     "spread_pips": spr[i0] / pip if cfg.spread == "bar" else float(cfg.spread)}
        for w in cfg.pre_windows:
            j = _window(t, t0, w)
            hi, lo, end = h[j:i0].max(), l[j:i0].min(), c[i0 - 1]
            closes = np.concatenate([[o[j]], c[j:i0]])
            row[f"ret_{w}"] = (end - o[j]) / a
            row[f"range_{w}"] = (hi - lo) / a
            row[f"rv_{w}"] = float(np.sqrt(np.sum(np.diff(closes) ** 2))) / a
            row[f"pos_{w}"] = (end - lo) / (hi - lo) if hi > lo else 0.5
        jb = _window(t, t0, cfg.box_minutes)
        box_hi, box_lo = h[jb:i0].max(), l[jb:i0].min()
        row.update(box_hi=box_hi, box_lo=box_lo, box_pips=(box_hi - box_lo) / pip, box_atr=(box_hi - box_lo) / a)

        if outcomes:
            kH = int(np.searchsorted(t, t0 + H * _MIN, "left")) - 1
            if (kH - i0 + 1) * bar_min < cfg.min_coverage * H:
                dropped["post_coverage"] += 1
                continue
            for hz in cfg.horizons:
                k = int(np.searchsorted(t, t0 + hz * _MIN, "left")) - 1
                row[f"fwd_{hz}_pips"] = (c[k] - entry) / pip
                row[f"fwd_{hz}"] = (c[k] - entry) / a
                row[f"mfe_{hz}"] = (h[i0:k + 1].max() - entry) / pip
                row[f"mae_{hz}"] = (l[i0:k + 1].min() - entry) / pip
            run_hi = np.maximum.accumulate(h[i0:kH + 1])
            run_lo = np.minimum.accumulate(l[i0:kH + 1])
            mins = (t[i0:kH + 1] - t0) / _MIN + bar_min  # minutes at each bar's close

            def first(i: int, mins: np.ndarray = mins) -> float | None:
                return float(mins[i]) if i < len(mins) else None

            for x in cfg.hit_pips:
                iu = int(np.searchsorted(run_hi, entry + x * pip, "left"))
                idn = int(np.searchsorted(-run_lo, -(entry - x * pip), "left"))
                up, dn = first(iu), first(idn)
                row[f"up_{x:g}_min"], row[f"dn_{x:g}_min"] = up, dn
                uu, dd = up if up is not None else np.inf, dn if dn is not None else np.inf
                row[f"first_{x:g}"] = 0 if uu == dd else (1 if uu < dd else -1)
            ib_up = int(np.searchsorted(run_hi, box_hi, "right"))      # first bar with high > box_hi
            ib_dn = int(np.searchsorted(-run_lo, -box_lo, "right"))    # first bar with low < box_lo
            side = 0 if ib_up == ib_dn else (1 if ib_up < ib_dn else -1)
            row["brk_side"] = side
            if side:
                ib = ib_up if side > 0 else ib_dn
                level = box_hi if side > 0 else box_lo
                seg_h, seg_l = h[i0 + ib:kH + 1], l[i0 + ib:kH + 1]
                row["brk_min"] = float(mins[ib])
                row["brk_follow_pips"] = side * (c[kH] - level) / pip
                best, worst = (seg_h.max(), seg_l.min()) if side > 0 else (seg_l.min(), seg_h.max())
                row["brk_mfe_pips"] = side * (best - level) / pip
                row["brk_mae_pips"] = side * (worst - level) / pip
            else:
                row.update(brk_min=None, brk_follow_pips=None, brk_mfe_pips=None, brk_mae_pips=None)
            if cfg.keep_paths:
                idx = np.searchsorted(t, t0 + offsets * _MIN, "left") - 1
                p = (c[np.clip(idx, 0, None)] - entry) / pip
                p[idx < 0] = np.nan
                paths.append(p.astype(np.float32))
        rows.append(row)

    frame = pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()
    mat = np.vstack(paths) if (outcomes and cfg.keep_paths and paths) else None
    return frame, mat, offsets, dropped


#!================================================================================(80)
#! all symbols
#!--------------------------------------------------------------------------------(80)
def build_events(bars: Mapping[str, pl.DataFrame], cfg: BreakoutConfig) -> EventSet:
    """ The event table for cfg.symbols, with cross features from every other loaded symbol. """
    first = bars[cfg.symbols[0]]
    t_min, t_max = first["time"].min(), first["time"].max()
    events = event_times(cfg.open_time, (t_min - timedelta(days=1)).date(), (t_max + timedelta(days=1)).date(),
                         cfg.weekdays)

    pre_tables: dict[str, pl.DataFrame] = {}
    frames, mats, dropped = [], [], {}
    offsets = np.arange(-max(cfg.pre_windows), cfg.max_horizon + 1)
    for sym, df in bars.items():
        studied = sym in cfg.symbols
        fr, mat, offsets, drop = _symbol_events(df, events, cfg, sym, outcomes=studied)
        if studied:
            dropped[sym] = drop
        if fr.is_empty():
            continue
        cols = [f"{k}_{w}" for w in cfg.pre_windows for k in ("ret", "range")]
        pre_tables[sym] = fr.select("t0", *[pl.col(c).alias(f"x_{sym}_{c}") for c in cols])
        if studied:
            frames.append(fr)
            mats.append(mat)

    out = []
    for fr in frames:
        sym = fr["symbol"][0]
        for other, pre in pre_tables.items():
            if other != sym:
                fr = fr.join(pre, on="t0", how="left", maintain_order="left")  # rows stay aligned with paths
        out.append(fr)
    frame = pl.concat(out, how="diagonal_relaxed") if out else pl.DataFrame()
    paths = np.vstack([m for m in mats if m is not None]) if cfg.keep_paths and any(m is not None for m in mats) else None
    return EventSet(frame=frame, paths=paths, offsets=offsets, dropped=dropped)
