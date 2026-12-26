#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual`: custom currency strength indices from pair bars

    cfg  = StrengthConfig(interval="1HOUR")                 # 8 majors, all pairs found in the lake
    rets = strength_returns(pair_returns(load_closes(lake, cfg, [2023, 2024])), cfg)
    lvl  = levels(rets, cfg.currencies)                     # 100 * exp(cumulative), per currency

    out  = GROUP.common().partitioned("strength")           # runs/manual/common/data/strength/
    build(lake, out, cfg, years=range(2013, 2025))          # one file per year, under the config hash
    rets = load_strength(out, cfg, years=[2023, 2024])

Model
-----
Each currency X has an unobserved log value v_X. A pair's mid price is
units of quote per unit of base, so log P_XY = v_X - v_Y and, per bar,

    r_XY = s_X - s_Y          (s = change in v; r = log return of the pair)

With 8 currencies there are 28 pairs and only 7 free strengths (adding the
same amount to every s changes nothing), so each bar is solved by least
squares with sum(s) = 0. On a complete set of pairs this has a closed form:

    s_X = (1/n) * sum over Y of r_XY        (r_XX = 0, r_YX = -r_XY)

i.e. X against an equal-weighted basket of all n currencies, itself
included. `basket="others"` rescales by n/(n-1): X against the equal-weighted
basket of the *other* currencies (the TradingView-style "EUR index" reading).
Bars with missing pairs use the least-squares solution on the pairs present,
so the definition doesn't change when a pair is missing.

Each bar also gets `fit_rms`: how far the pairs are from fitting r_XY = s_X - s_Y
exactly (in bp of log return). Mid prices across pairs are nearly arbitrage-
free, so this is small; large values point at stale or bad bars.

Columns of a strength frame
---------------------------
    time                bar open time (the value is at the bar's close, as for the pair bars)
    <CCY>               log strength change over the bar (None if not enough pairs)
    <CCY>_pairs         pairs used for that currency on that bar
    pairs               pairs present on the bar
    fit_rms_bp          rms of r_XY - (s_X - s_Y) over the pairs used, in bp

`levels` turns the returns into an index (missing returns count as 0, so a
level stays flat while unknown). The base (100) is arbitrary: rebase to the
first row you look at.

Weighted indices (`weighted_returns`) are a different object: one target
currency against fixed counter-currency weights, the way the ICE dollar index
(DXY) is built: log DXY change = sum_Y w_Y * r_USD,Y.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import ClassVar, Literal

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, field_validator

from fxtlake.core.hashing import content_hash
from fxtlake.core.io.partitioned import PartitionedDir, PartitionKey
from fxtlake.paths import Lake

__all__ = [
    "MAJORS",
    "DXY_WEIGHTS",
    "STRENGTH_TYPE",
    "StrengthConfig",
    "StrengthKey",
    "pairs_for",
    "available_pairs",
    "load_closes",
    "pair_returns",
    "strength_returns",
    "weighted_returns",
    "levels",
    "rebase",
    "contributions",
    "trend_z",
    "pair_legs",
    "leg_share",
    "build",
    "load_strength",
    "built_years",
]

#: the 8 majors; order is the column order of every strength frame
MAJORS: tuple[str, ...] = ("EUR", "USD", "JPY", "GBP", "CHF", "AUD", "CAD", "NZD")

#: ICE US Dollar Index weights (counter currencies of USD). SEK isn't in the 28 majors pairs.
DXY_WEIGHTS: dict[str, float] = {
    "EUR": 0.576, "JPY": 0.136, "GBP": 0.119, "CAD": 0.091, "SEK": 0.042, "CHF": 0.036,
}

#: type id the config is hashed under; bump the version when the method changes
STRENGTH_TYPE = "manual/strength@1"

CONFIG_FILE = "config.json"


#!================================================================================(80)
#! config + layout
#!--------------------------------------------------------------------------------(80)
class StrengthConfig(BaseModel):
    """ Everything that changes the stored numbers (hashed). """
    model_config = ConfigDict(frozen=True, extra="forbid")

    currencies: tuple[str, ...] = MAJORS
    interval: str = "1HOUR"
    price: str = "mid_close"
    #: "all": vs equal-weighted basket of all n currencies; "others": vs the other n-1
    basket: Literal["all", "others"] = "others"
    #: a pair's last close is carried forward this many bars when it has no bar
    max_fill: int = 3
    #: a currency needs at least this many usable pairs on a bar, else its value is None
    min_pairs: int = 5

    @field_validator("currencies")
    @classmethod
    def _ccys(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if len(v) < 3 or len(set(v)) != len(v) or not all(len(c) == 3 and c.isalpha() and c.isupper() for c in v):
            raise ValueError(f"need 3+ distinct 3-letter upper-case currency codes, got {v}")
        return v

    @property
    def hash(self) -> str:
        return content_hash(STRENGTH_TYPE, self.model_dump(mode="json"))


class StrengthKey(PartitionKey):
    """ config/source/market/interval/year/strength-<year>.parquet """
    FILE_GLOB: ClassVar[str] = "*.parquet"

    config:   str
    source:   str
    market:   str
    interval: str
    year:     int

    @property
    def filename(self) -> str:
        return f"strength-{self.year}.parquet"


#!================================================================================(80)
#! pairs
#!--------------------------------------------------------------------------------(80)
def pairs_for(currencies: Sequence[str], symbols: Iterable[str]) -> list[str]:
    """ Symbols that are a pair of two listed currencies (BASEQUOTE), sorted. """
    ccy = set(currencies)
    return sorted({s for s in symbols if len(s) == 6 and s[:3] in ccy and s[3:] in ccy and s[:3] != s[3:]})


def available_pairs(lake: Lake, cfg: StrengthConfig, *, source: str = "dukascopy",
                    market: str = "forex", year: int | None = None) -> list[str]:
    """ Pairs of `cfg.currencies` with derived bars at `cfg.interval` (in `year`, if given). """
    filt = {"source": source, "market": market, "interval": cfg.interval}
    if year is not None:
        filt["year"] = year
    return pairs_for(cfg.currencies, {k.symbol for k, _p in lake.derived.scan(**filt)})


#!================================================================================(80)
#! loading
#!--------------------------------------------------------------------------------(80)
def load_closes(lake: Lake, cfg: StrengthConfig, years: Sequence[int], *, pairs: Sequence[str] | None = None,
                source: str = "dukascopy", market: str = "forex") -> pl.DataFrame:
    """ Wide frame: time + one close column per pair, on the union of the pairs' bar times.

        A pair without a bar at a time keeps its last close for up to `cfg.max_fill`
        bars, then is None. Pairs with no files in `years` are left out.
    """
    years = sorted(int(y) for y in years)
    pairs = list(pairs) if pairs is not None else available_pairs(lake, cfg, source=source, market=market)
    frames = []
    for sym in pairs:
        found = [y for y in years if lake.derived.scan(source=source, market=market, symbol=sym,
                                                       interval=cfg.interval, year=y)]
        if not found:
            continue
        lf = pl.concat([
            lake.scan_lf("derived", keys=False, source=source, market=market, symbol=sym,
                         interval=cfg.interval, year=y)
            for y in found
        ])
        frames.append(lf.select("time", pl.col(cfg.price).cast(pl.Float64).alias("close"),
                                pl.lit(sym).alias("symbol")))
    if not frames:
        raise FileNotFoundError(f"no {cfg.interval} bars for {cfg.currencies} in {years}")
    long = pl.concat(frames).collect()
    wide = long.pivot(on="symbol", index="time", values="close", aggregate_function="last").sort("time")
    cols = [p for p in pairs if p in wide.columns]
    return wide.select("time", *[pl.col(c).forward_fill(limit=cfg.max_fill) for c in cols])


def pair_returns(closes: pl.DataFrame) -> pl.DataFrame:
    """ Log return per bar for every pair column (None where either close is missing). """
    pairs = [c for c in closes.columns if c != "time"]
    return closes.select("time", *[pl.col(p).log().diff().alias(p) for p in pairs])


#!================================================================================(80)
#! least-squares strength
#!--------------------------------------------------------------------------------(80)
def _active(avail: np.ndarray, idx: np.ndarray, n: int, min_pairs: int) -> tuple[np.ndarray, np.ndarray]:
    """ Drop currencies below `min_pairs` usable pairs until stable.
        Returns (active T x n, usable T x P). """
    act = np.ones((avail.shape[0], n), dtype=bool)
    for _ in range(n + 1):
        use = avail & act[:, idx[:, 0]] & act[:, idx[:, 1]]
        deg = np.zeros(act.shape, dtype=np.int64)
        np.add.at(deg.T, idx[:, 0], use.T)
        np.add.at(deg.T, idx[:, 1], use.T)
        new = act & (deg >= min_pairs)
        if (new == act).all():
            break
        act = new
    use = avail & act[:, idx[:, 0]] & act[:, idx[:, 1]]
    return act, use


def _solve(r: np.ndarray, use: np.ndarray, act: np.ndarray, idx: np.ndarray, chunk: int = 50_000) -> np.ndarray:
    """ Per row: min sum over used pairs (r - (s_i - s_j))^2, sum(s over active) = 0.
        Normal equations (L + J_active + I_inactive) s = b, solved in batches. """
    t, n = act.shape
    out = np.zeros((t, n))
    w_all = np.where(use, 1.0, 0.0)
    rz = np.where(use, r, 0.0)
    i, j = idx[:, 0], idx[:, 1]
    for a in range(0, t, chunk):
        sl = slice(a, min(a + chunk, t))
        w, x, ac = w_all[sl], rz[sl], act[sl].astype(float)
        m = np.zeros((w.shape[0], n, n))
        b = np.zeros((w.shape[0], n))
        for p in range(len(idx)):
            m[:, i[p], i[p]] += w[:, p]
            m[:, j[p], j[p]] += w[:, p]
            m[:, i[p], j[p]] -= w[:, p]
            m[:, j[p], i[p]] -= w[:, p]
            b[:, i[p]] += x[:, p]
            b[:, j[p]] -= x[:, p]
        m += ac[:, :, None] * ac[:, None, :]
        m[:, np.arange(n), np.arange(n)] += 1.0 - ac
        out[sl] = np.linalg.solve(m, b[:, :, None])[:, :, 0]
    return out


def strength_returns(returns: pl.DataFrame, cfg: StrengthConfig) -> pl.DataFrame:
    """ Per-bar currency strength from pair log returns (see module doc for the columns). """
    ccy = list(cfg.currencies)
    pos = {c: k for k, c in enumerate(ccy)}
    pairs = pairs_for(ccy, returns.columns)
    if not pairs:
        raise ValueError(f"no pairs of {ccy} among {returns.columns}")
    idx = np.array([(pos[p[:3]], pos[p[3:]]) for p in pairs], dtype=np.int64)
    r = returns.select(pairs).to_numpy().astype(float)                  # None -> nan
    avail = np.isfinite(r)
    n = len(ccy)

    act, use = _active(avail, idx, n, cfg.min_pairs)
    s = _solve(r, use, act, idx)

    fit = np.where(use, r - (s[:, idx[:, 0]] - s[:, idx[:, 1]]), 0.0)
    k = use.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        rms = np.sqrt((fit ** 2).sum(axis=1) / k) * 1e4
    if cfg.basket == "others":
        m = act.sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            s = s * np.where(m > 1, m / (m - 1), np.nan)[:, None]

    deg = np.zeros(act.shape, dtype=np.int64)
    np.add.at(deg.T, idx[:, 0], use.T)
    np.add.at(deg.T, idx[:, 1], use.T)

    cols: list[pl.Series] = []
    for c, kk in pos.items():
        cols.append(pl.Series(c, np.where(act[:, kk], s[:, kk], np.nan)).fill_nan(None))
    for c, kk in pos.items():
        cols.append(pl.Series(f"{c}_pairs", deg[:, kk], dtype=pl.Int8))
    cols.append(pl.Series("pairs", avail.sum(axis=1), dtype=pl.Int16))
    cols.append(pl.Series("fit_rms_bp", np.where(k > 0, rms, np.nan)).fill_nan(None))
    return returns.select("time").with_columns(cols)


#!================================================================================(80)
#! weighted (DXY-style) index
#!--------------------------------------------------------------------------------(80)
def weighted_returns(returns: pl.DataFrame, target: str, weights: Mapping[str, float], *,
                     renormalize: bool = True) -> pl.DataFrame:
    """ time + `<target>_w`: sum_Y w_Y * r_target,Y over counter currencies Y with a pair.

        `renormalize`: rescale the weights of the counters that have a pair to sum to 1
        (e.g. DXY without SEK: the remaining 95.8% scaled up). Per bar, a missing pair
        gives None (no per-bar renormalising, so the index means the same every bar).
    """
    terms, used = [], {}
    for y, w in weights.items():
        if f"{target}{y}" in returns.columns:
            terms.append(pl.col(f"{target}{y}") * w)
        elif f"{y}{target}" in returns.columns:
            terms.append(-pl.col(f"{y}{target}") * w)
        else:
            continue
        used[y] = w
    if not terms:
        raise ValueError(f"no {target} pairs for counters {sorted(weights)}")
    total = sum(used.values()) if renormalize else 1.0
    return returns.select("time", (pl.sum_horizontal(terms, ignore_nulls=False) / total).alias(f"{target}_w"))


#!================================================================================(80)
#! levels, drivers, trend
#!--------------------------------------------------------------------------------(80)
def levels(rets: pl.DataFrame, columns: Sequence[str], base: float = 100.0) -> pl.DataFrame:
    """ time + base * exp(cumulative log return) per column (missing returns count as 0). """
    return rets.select("time", *[(base * pl.col(c).fill_null(0.0).cum_sum().exp()).alias(c) for c in columns])


def rebase(lvl: pl.DataFrame, base: float = 100.0) -> pl.DataFrame:
    """ Every non-time column divided by its first value, times `base`. """
    cols = [c for c in lvl.columns if c != "time"]
    return lvl.select("time", *[(pl.col(c) / pl.col(c).first() * base).alias(c) for c in cols])


def contributions(returns: pl.DataFrame, target: str, currencies: Sequence[str]) -> pl.DataFrame:
    """ Who moved `target` over the rows given: per counter currency Y,

            move_bp     sum of r_target,Y (positive = target gained against Y)
            share       move / sum of |moves|, signed

        A target rising against everything is "its own" move; a rise against one
        or two counters only is mostly those counters weakening.
    """
    rows = []
    for y in currencies:
        if y == target:
            continue
        if f"{target}{y}" in returns.columns:
            v = returns[f"{target}{y}"].sum()
            pair = f"{target}{y}"
        elif f"{y}{target}" in returns.columns:
            v = -returns[f"{y}{target}"].sum()
            pair = f"{y}{target}"
        else:
            continue
        rows.append((y, pair, float(v) * 1e4))
    df = pl.DataFrame(rows, schema={"counter": pl.String, "pair": pl.String, "move_bp": pl.Float64}, orient="row")
    tot = df["move_bp"].abs().sum() or 1.0
    return df.with_columns((pl.col("move_bp") / tot).alias("share")).sort("move_bp", descending=True)


def trend_z(rets: pl.DataFrame, columns: Sequence[str], horizon: int, vol_window: int = 120) -> pl.DataFrame:
    """ time + per column: horizon-bar change / (rolling std of 1-bar changes * sqrt(horizon)).

        Causal: row i uses rows <= i. Same scaling as the pipeline's `ret_{h}_z`, so
        a value of 2 means a 2-sigma move over the horizon whatever the currency's volatility.
    """
    out = []
    for c in columns:
        x = pl.col(c).fill_null(0.0)
        vol = pl.col(c).rolling_std(vol_window, min_samples=max(2, vol_window // 2))
        out.append((x.rolling_sum(horizon) / (vol * horizon ** 0.5)).alias(c))
    return rets.select("time", *out)


#!================================================================================(80)
#! a pair split into its two currency legs
#!--------------------------------------------------------------------------------(80)
def pair_legs(rets: pl.DataFrame, pair_rets: pl.DataFrame, pair: str, cfg: StrengthConfig) -> pl.DataFrame:
    """ A pair's per-bar log return split into what each currency contributed:

            pair    = base_leg + quote_leg + resid
            base_leg  = s_base,  quote_leg = -s_quote      (least-squares strengths)

        `rets` is a strength frame (any basket: "others" values are scaled back to the
        all-currency basket, where s_X - s_Y fits r_XY). `pair_rets` holds the pair's
        return column; rows are matched on time. resid is the part the two strengths
        don't explain (small, see fit_rms_bp).
    """
    base, quote = pair[:3], pair[3:]
    ccy = list(cfg.currencies)
    if base not in ccy or quote not in ccy:
        raise ValueError(f"{pair} isn't a pair of {ccy}")
    if cfg.basket == "others":
        m = pl.sum_horizontal(pl.col(c).is_not_null().cast(pl.Int32) for c in ccy)
        k = pl.when(m > 1).then((m - 1) / m).otherwise(None)
    else:
        k = pl.lit(1.0)
    return (
        rets.select("time", (pl.col(base) * k).alias("base_leg"), (-pl.col(quote) * k).alias("quote_leg"))
        .join(pair_rets.select("time", pl.col(pair).alias("pair")), on="time", how="left")
        .with_columns((pl.col("pair") - pl.col("base_leg") - pl.col("quote_leg")).alias("resid"))
    )


def leg_share(legs: pl.DataFrame, window: str, *, leg: str = "quote_leg") -> pl.DataFrame:
    """ time + `share`: over the trailing `window` (polars duration, e.g. "20d"),
        |sum of `leg`| / (|sum base_leg| + |sum quote_leg|), in [0, 1].

        0.5 = both currencies moved the pair equally; near 1 = `leg`'s currency
        did nearly all of it. Causal (window ends at each row).
    """
    other = "base_leg" if leg == "quote_leg" else "quote_leg"
    a = pl.col(leg).fill_null(0.0).rolling_sum_by("time", window_size=window).abs()
    b = pl.col(other).fill_null(0.0).rolling_sum_by("time", window_size=window).abs()
    return legs.select("time", pl.when(a + b > 0).then(a / (a + b)).otherwise(None).alias("share"))


#!================================================================================(80)
#! storage
#!--------------------------------------------------------------------------------(80)
def _config_dir(out: PartitionedDir, cfg: StrengthConfig) -> Path:
    return out.root / f"config={cfg.hash}"


def build(lake: Lake, out: PartitionedDir, cfg: StrengthConfig, years: Iterable[int], *,
          source: str = "dukascopy", market: str = "forex", overwrite: bool = False) -> list[Path]:
    """ One strength file per year under `config=<hash>/`. The first bar of a year
        uses the previous year's last closes when that year is in the lake.
        Existing files are kept unless `overwrite`. Returns the files written. """
    cdir = _config_dir(out, cfg)
    cdir.mkdir(parents=True, exist_ok=True)
    cfile = cdir / CONFIG_FILE
    if not cfile.exists():
        cfile.write_text(json.dumps({"type": STRENGTH_TYPE, "hash": cfg.hash,
                                     "config": cfg.model_dump(mode="json")}, indent=2))
    written = []
    for y in sorted(int(v) for v in years):
        key = StrengthKey(config=cfg.hash, source=source, market=market, interval=cfg.interval, year=y)
        path = out.file(key)
        if path.exists() and not overwrite:
            continue
        pairs = available_pairs(lake, cfg, source=source, market=market, year=y)
        if not pairs:
            continue
        closes = load_closes(lake, cfg, [y - 1, y], pairs=pairs, source=source, market=market)
        rets = strength_returns(pair_returns(closes), cfg).filter(pl.col("time").dt.year() == y)
        path.parent.mkdir(parents=True, exist_ok=True)
        rets.write_parquet(path)
        written.append(path)
    return written


def built_years(out: PartitionedDir, cfg: StrengthConfig, *, source: str = "dukascopy",
                market: str = "forex") -> list[int]:
    if not _config_dir(out, cfg).exists():
        return []
    return sorted(k.year for k, _p in out.scan(config=cfg.hash, source=source, market=market,
                                               interval=cfg.interval))


def load_strength(out: PartitionedDir, cfg: StrengthConfig | str, years: Iterable[int], *,
                  interval: str | None = None, source: str = "dukascopy", market: str = "forex") -> pl.DataFrame:
    """ Stored strength frames for `years`, concatenated in time order. `cfg` may be a
        config hash (then give `interval`). Missing years are skipped. """
    h = cfg.hash if isinstance(cfg, StrengthConfig) else cfg
    iv = cfg.interval if isinstance(cfg, StrengthConfig) else interval
    if iv is None:
        raise ValueError("give interval= with a config hash")
    found = {k.year: p for k, p in out.scan(config=h, source=source, market=market, interval=iv)}
    paths = [found[y] for y in sorted(int(v) for v in years) if y in found]
    if not paths:
        raise FileNotFoundError(f"no strength files for config {h} {iv} in {sorted(years)}")
    return pl.concat([pl.read_parquet(p) for p in paths]).sort("time")
