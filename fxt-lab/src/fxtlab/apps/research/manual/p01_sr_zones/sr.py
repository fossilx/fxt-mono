#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p01_sr_zones: support/resistance zones from clustered pivots

    piv   = zigzag(bars, atr_mult=3)
    zones = zones_at(piv, as_of=i, width=0.5 * atr(bars)[i])      # what a trader sees at bar i
    zones = zones_at(piv, i, width=w, lookback=6000, max_width=3 * w)   # last ~year of 1H pivots, no chaining
    tests = zone_tests(bars, zones, start=i + 1, end=i + 500, scale=atr(bars), react=1.0)
    walk  = walk_forward(bars, piv, scale=atr(bars), width=0.5, lookback=6000)   # tests pooled over many as_of
    multi = combine_zones({"1h": z1, "4h": z4, "1d": zd}, weights={"1h": 1, "4h": 2, "1d": 4})

Zones: confirmed pivots (only those known at `as_of`), sorted by price and
merged greedily while the gap to the cluster's running mean is < `width`
and the cluster's total range stays <= `max_width`. Without the cap, dense
runs of slightly offset levels merge into zones up to ~2 x `width` wide
(the running mean follows the cluster up). `lookback`
keeps only pivots from the last N bars: old levels still score low, but
without it they still form zones. Each zone keeps

    low, high, center       price band (the pivots' range, padded to at least `width`)
    touches                 pivots in the cluster (n_highs + n_lows)
    last_idx                most recent pivot bar in the zone
    score                   sum of exp(-(as_of - pivot_idx) / half_life): recent, repeated touches rank higher

Zone tests: after `start`, the first time price enters each zone from one
side. Then whichever comes first: a close `react` x scale beyond the side it
came from (`held`), or a close `react` x scale through the other side
(`broke`), or neither by `end` (`open`). Both use closes, so the two outcomes
are judged the same way.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Callable

import numpy as np
import polars as pl

from fxtlab.apps.research.manual.common.bars import as_arrays
from fxtlab.apps.research.manual.common.pivots import known_at

__all__ = ["zones_at", "zone_tests", "random_zones", "walk_forward", "walk_forward_fn", "held_summary", "combine_zones"]


#!================================================================================(80)
#! zones
#!--------------------------------------------------------------------------------(80)
def zones_at(
    pivots: pl.DataFrame,
    as_of: int,
    width: float,
    *,
    lookback: int | None = None,
    half_life: float = 500.0,
    min_touches: int = 2,
    max_width: float | None = None,
) -> pl.DataFrame:
    """ Zones from the pivots confirmed by bar `as_of` (optionally only the last `lookback` bars,
        and no zone wider than `max_width`). """
    p = known_at(pivots, as_of)
    if lookback is not None:
        p = p.filter(pl.col("idx") >= as_of - lookback)
    p = p.sort("price")
    price = p["price"].to_numpy()
    idx = p["idx"].to_numpy()
    kind = p["kind"].to_numpy()

    clusters: list[list[int]] = []
    for k in range(len(price)):
        if (clusters and price[k] - price[clusters[-1]].mean() < width
                and (max_width is None or price[k] - price[clusters[-1][0]] <= max_width)):
            clusters[-1].append(k)
        else:
            clusters.append([k])

    rows = []
    for c in clusters:
        if len(c) < min_touches:
            continue
        pr = price[c]
        lo, hi = pr.min(), pr.max()
        pad = max(0.0, (width - (hi - lo)) / 2)
        rows.append({
            "low": lo - pad, "high": hi + pad, "center": float(pr.mean()),
            "touches": len(c), "n_highs": int((kind[c] > 0).sum()), "n_lows": int((kind[c] < 0).sum()),
            "last_idx": int(idx[c].max()),
            "score": float(np.exp(-(as_of - idx[c]) / half_life).sum()),
        })
    schema = {"low": pl.Float64, "high": pl.Float64, "center": pl.Float64, "touches": pl.Int64,
              "n_highs": pl.Int64, "n_lows": pl.Int64, "last_idx": pl.Int64, "score": pl.Float64}
    return pl.DataFrame(rows, schema=schema).sort("score", descending=True)


#!================================================================================(80)
#! do zones hold?
#!--------------------------------------------------------------------------------(80)
#: zone columns copied into zone_tests output when present
PASS_THROUGH = ("tf", "weight", "wscore", "confluence")


def zone_tests(
    bars: pl.DataFrame,
    zones: pl.DataFrame,
    start: int,
    end: int,
    scale: np.ndarray,
    react: float = 1.0,
) -> pl.DataFrame:
    """ First test of each zone in bars [start, end): held / broke / open (see module doc). """
    high, low, close = as_arrays(bars)
    end = min(end, len(close))
    out = []
    for z in zones.iter_rows(named=True):
        zl, zh = z["low"], z["high"]
        res = {"center": z["center"], "touches": z["touches"], "score": z["score"],
               "from": None, "test_idx": None, "outcome": "untested", "bars_to_outcome": None}
        if start < 1 or start >= end:
            out.append(res)
            continue
        side = 1 if close[start - 1] > zh else (-1 if close[start - 1] < zl else 0)
        if side == 0:                                     # already inside: not a clean test
            res["outcome"] = "inside"
            out.append(res)
            continue
        for i in range(start, end):
            entered = low[i] <= zh if side > 0 else high[i] >= zl
            if not entered:
                continue
            res.update({"from": "above" if side > 0 else "below", "test_idx": i, "outcome": "open"})
            d = react * scale[i]
            for j in range(i, end):
                if side > 0:                              # support test
                    if close[j] < zl - d:
                        res.update(outcome="broke", bars_to_outcome=j - i)
                        break
                    if close[j] > zh + d:
                        res.update(outcome="held", bars_to_outcome=j - i)
                        break
                else:                                     # resistance test
                    if close[j] > zh + d:
                        res.update(outcome="broke", bars_to_outcome=j - i)
                        break
                    if close[j] < zl - d:
                        res.update(outcome="held", bars_to_outcome=j - i)
                        break
            break
        out.append(res)
    schema = {"center": pl.Float64, "touches": pl.Int64, "score": pl.Float64, "from": pl.Utf8,
              "test_idx": pl.Int64, "outcome": pl.Utf8, "bars_to_outcome": pl.Int64}
    df = pl.DataFrame(out, schema=schema)
    extra = [c for c in PASS_THROUGH if c in zones.columns]          # e.g. multi-timeframe labels
    return df.with_columns(zones.select(extra)) if extra else df


def random_zones(zones: pl.DataFrame, lo: float, hi: float, seed: int = 0) -> pl.DataFrame:
    """ Control: the same number of zones, same widths, at uniform random prices in [lo, hi]. """
    rng = np.random.default_rng(seed)
    w = (zones["high"] - zones["low"]).to_numpy()
    c = rng.uniform(lo, hi, size=len(w))
    return zones.with_columns(
        pl.Series("center", c), pl.Series("low", c - w / 2), pl.Series("high", c + w / 2),
    )


#!================================================================================(80)
#! walk forward
#!--------------------------------------------------------------------------------(80)
def walk_forward_fn(
    bars: pl.DataFrame,
    scale: np.ndarray,
    zones_fn: Callable[[int], pl.DataFrame],
    *,
    react: float = 1.0,
    step: int = 120,
    horizon: int = 240,
    top_k: int = 4,
    warmup: int = 500,
    range_bars: int = 500,
    seed: int = 0,
) -> pl.DataFrame:
    """ Zone tests pooled over `as_of` = warmup, warmup + step, ...

        At each stop t: `zones_fn(t).head(top_k)` (already ranked, using only
        what is known at t) and as many random zones of the same widths in the
        price range of the last `range_bars` bars; each tested over the next
        `horizon` bars with `react` x scale. Column `kind` is "zones" or "random".
    """
    close = bars["close"].to_numpy()
    rows = []
    for i, t in enumerate(range(warmup, bars.height - horizon, step)):
        z = zones_fn(t).head(top_k)
        if z.is_empty():
            continue
        lo = max(0, t - range_bars)
        rz = random_zones(z, close[lo:t].min(), close[lo:t].max(), seed=seed * 100_003 + i)
        for kind, zz in (("zones", z), ("random", rz)):
            r = zone_tests(bars, zz, t + 1, t + 1 + horizon, scale=scale, react=react)
            rows.append(r.with_columns(pl.lit(kind).alias("kind"), pl.lit(t, dtype=pl.Int64).alias("as_of")))
    return pl.concat(rows, how="diagonal") if rows else pl.DataFrame()


def walk_forward(
    bars: pl.DataFrame,
    pivots: pl.DataFrame,
    scale: np.ndarray,
    *,
    width: float = 0.5,
    lookback: int | None = None,
    max_width: float | None = None,
    **kw,
) -> pl.DataFrame:
    """ `walk_forward_fn` with `zones_at(pivots, t, ...)`; `width` / `max_width` in units of scale[t]. """
    def zones_fn(t: int) -> pl.DataFrame:
        return zones_at(pivots, t, width=width * scale[t], lookback=lookback,
                        max_width=None if max_width is None else max_width * scale[t])
    return walk_forward_fn(bars, scale, zones_fn, **kw)


def held_summary(walk: pl.DataFrame, by: tuple[str, ...] = ("kind",)) -> pl.DataFrame:
    """ Held rate among resolved tests (held or broke), per group. """
    if walk.is_empty():
        return pl.DataFrame()
    return (
        walk.filter(pl.col("outcome").is_in(["held", "broke"]))
        .group_by(*by).agg(
            pl.len().alias("resolved_tests"),
            (pl.col("outcome") == "held").mean().round(3).alias("held_rate"),
            pl.col("bars_to_outcome").median().alias("median_bars"),
        ).sort(*by)
    )


#!================================================================================(80)
#! several timeframes
#!--------------------------------------------------------------------------------(80)
def combine_zones(zones: dict[str, pl.DataFrame], weights: dict[str, float] | None = None) -> pl.DataFrame:
    """ Zones from several timeframes in one table.

        tf            which timeframe the zone came from
        weight        weights[tf] (default 1)
        wscore        score x weight
        confluence    how many *other* timeframes have a zone overlapping this one
    """
    weights = weights or {}
    parts = [z.with_columns(pl.lit(tf).alias("tf"), pl.lit(float(weights.get(tf, 1.0))).alias("weight"))
             for tf, z in zones.items() if not z.is_empty()]
    if not parts:
        return pl.DataFrame()
    allz = pl.concat(parts).with_columns((pl.col("score") * pl.col("weight")).alias("wscore"))
    lo, hi, tf = allz["low"].to_numpy(), allz["high"].to_numpy(), allz["tf"].to_numpy()
    conf = [len({tf[j] for j in range(len(lo)) if tf[j] != tf[i] and lo[j] <= hi[i] and hi[j] >= lo[i]})
            for i in range(len(lo))]
    return allz.with_columns(pl.Series("confluence", conf, dtype=pl.Int64)).sort("wscore", descending=True)
