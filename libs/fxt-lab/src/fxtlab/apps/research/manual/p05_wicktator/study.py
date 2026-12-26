#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p05_wicktator: the two tests

    setups, calls = pair_setups(msgs), index_calls(msgs)
    res = run_study(get_lake(), cfg, setups, calls)       # loads what it needs from the lake
    res = study_from_data(cfg, setups, calls, closes, markets)   # the same from frames (tests, notebook)
    res.direction()        test 1: per (test, horizon) n, mean bp, mean z, hit rate, clustered t, permutation p
    res.trades()           test 2: policy x kind (real / random) summary
    res.vs_random()        test 2: real net R per trade against the random-side seeds
    res.by_side()          longs and shorts apart (real)
    res.conclusions()      the pre-registered reading
    res.save(results_dir()) / WickResults.load(path)

Test 1 works on hourly closes: pair mid closes, and currency indices built from
them (manual.common.strength). A call at time t is measured from the first hourly
close after t (nothing before the post is used) to the first close at least H hours
later. `z` = signed log move / (trailing hourly vol x sqrt(bars)).

Test 2 turns every setup into a proposal with a mechanical trigger and stop
(config.py), and runs it through fxtlab.manager's broker under frozen policies. The
control is the same setups with a random side (and the same trigger, so the
random side has to break out its own way too). Calls are tested on the pairs the
lake has; anything else is counted and skipped.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from fxtlake.paths import Lake
from fxtlab.manager.broker import EpisodeSet, run_policy
from fxtlab.manager.contract import check_proposals, proposal_id
from fxtlab.manager.market import US_PER_HOUR, MarketData, hourly_from_minutes
from fxtlab.manager.metrics import clustered_mean, summarize
from fxtlab.manager.testing import random_walk_minutes
from fxtlab.apps.research.manual.common.strength import load_closes, pair_returns, pairs_for, strength_returns

from .config import WickConfig

__all__ = [
    "WickResults", "run_study", "study_from_data", "study_years", "signed_moves", "permutation_p",
    "trigger_proposals", "random_sides", "synthetic_minutes",
]

REAL, RANDOM = "real", "random"
LOCKBOX_YEAR = 2024
PAIR_TEST, INDEX_TEST = "pair_setups", "index_calls"


#!================================================================================(80)
#! test 1: direction
#!--------------------------------------------------------------------------------(80)
def _hourly_series(closes: pl.DataFrame, col: str) -> tuple[np.ndarray, np.ndarray]:
    """ (close time in us, log level) for one column of a wide hourly frame; rows with no value dropped. """
    s = closes.select("time", col).drop_nulls()
    t = (s["time"].dt.cast_time_unit("us").dt.epoch("us").to_numpy() + US_PER_HOUR)
    return t, np.log(s[col].to_numpy().astype(float))


def signed_moves(t_close: np.ndarray, logv: np.ndarray, events: pl.DataFrame, horizons: tuple[int, ...],
                 vol_bars: int) -> pl.DataFrame:
    """ events: time, sign (+1 / -1), plus any columns to carry -> one row per (event, horizon) with
        bars, ret_bp (signed, in bp of log move), raw_z (unsigned move / vol x sqrt(bars)), z (signed).
        Events with no close after them, or not enough history for the vol, are left out. """
    rets = np.diff(logv, prepend=np.nan)
    vol = pl.Series(rets).rolling_std(vol_bars, min_samples=max(vol_bars // 2, 2)).to_numpy()
    ev_t = events["time"].dt.cast_time_unit("us").dt.epoch("us").to_numpy()
    rows = []
    for k, rec in enumerate(events.iter_rows(named=True)):
        i = int(np.searchsorted(t_close, ev_t[k], side="left"))
        if i >= len(t_close) or not np.isfinite(vol[i]) or vol[i] <= 0:
            continue
        for h in horizons:
            j = int(np.searchsorted(t_close, t_close[i] + h * US_PER_HOUR, side="left"))
            if j >= len(t_close):
                continue
            move, bars = logv[j] - logv[i], j - i
            raw_z = move / (vol[i] * math.sqrt(bars))
            rows.append({**rec, "horizon": h, "bars": bars, "ret_bp": rec["sign"] * move * 1e4,
                         "raw_z": raw_z, "z": rec["sign"] * raw_z})
    return pl.DataFrame(rows) if rows else pl.DataFrame()


def permutation_p(moves: pl.DataFrame, n: int, seed: int = 0, group: str = "key") -> float:
    """ One-sided p of mean z: the calls' sides shuffled within each `group` (pair / currency), so
        each instrument keeps its own mix of longs and shorts. (k + 1) / (n + 1). """
    if n == 0 or moves.height < 2:
        return float("nan")
    obs = float(moves["z"].mean())
    rng = np.random.default_rng(seed)
    raw = moves["raw_z"].to_numpy()
    sign = moves["sign"].to_numpy()
    keys = moves[group].to_numpy()
    groups = [np.flatnonzero(keys == g) for g in sorted(set(keys.tolist()))]
    hits = 0
    for _ in range(n):
        s = sign.copy()
        for g in groups:
            s[g] = rng.permutation(sign[g])
        hits += float((s * raw).mean()) >= obs - 1e-12
    return (hits + 1) / (n + 1)


def _direction_moves(cfg: WickConfig, setups: pl.DataFrame, calls: pl.DataFrame,
                     closes: pl.DataFrame) -> pl.DataFrame:
    vol_bars = cfg.vol_days * 24
    parts = []
    for sym in sorted(set(setups["symbol"].to_list()) & set(closes.columns)):
        t, lv = _hourly_series(closes, sym)
        ev = setups.filter(pl.col("symbol") == sym).select(
            "time", pl.col("side").cast(pl.Int64).alias("sign"), pl.col("symbol").alias("key"), "code")
        m = signed_moves(t, lv, ev, cfg.horizons_hours, vol_bars)
        if m.height:
            parts.append(m.with_columns(pl.lit(PAIR_TEST).alias("test")))
    calls = calls.filter(pl.col("bias") != 0)
    if calls.height and pairs_for(cfg.index.currencies, closes.columns):
        st = strength_returns(pair_returns(closes), cfg.index)
        lvl = st.select("time", *[pl.col(c).fill_null(0.0).cum_sum().exp().alias(c) for c in cfg.index.currencies])
        for ccy in sorted(set(calls["currency"].to_list()) & set(cfg.index.currencies)):
            t, lv = _hourly_series(lvl, ccy)
            ev = calls.filter(pl.col("currency") == ccy).select(
                "time", pl.col("bias").cast(pl.Int64).alias("sign"), pl.col("currency").alias("key"), "code")
            m = signed_moves(t, lv, ev, cfg.horizons_hours, vol_bars)
            if m.height:
                parts.append(m.with_columns(pl.lit(INDEX_TEST).alias("test")))
    if not parts:
        return pl.DataFrame()
    return pl.concat(parts, how="diagonal_relaxed").select(
        "test", "key", "code", "time", "sign", "horizon", "bars", "ret_bp", "raw_z", "z").sort("test", "time", "horizon")


def _direction_table(moves: pl.DataFrame, cfg: WickConfig) -> pl.DataFrame:
    if moves.height == 0:
        return pl.DataFrame()
    rows = []
    for (test, h), g in moves.group_by("test", "horizon", maintain_order=True):
        _m, _se, t = clustered_mean(g, "z", "time")
        rows.append({"test": test, "horizon": h, "n": g.height, "mean_bp": g["ret_bp"].mean(),
                     "mean_z": g["z"].mean(), "hit_rate": (g["ret_bp"] > 0).mean(), "t_cluster": t,
                     "p_perm": permutation_p(g, cfg.permutations, seed=cfg.synthetic_seed)})
    return pl.DataFrame(rows).sort("test", "horizon")


#!================================================================================(80)
#! test 2: trades
#!--------------------------------------------------------------------------------(80)
def random_sides(codes: list[str], seed: int) -> np.ndarray:
    """ +1 / -1 per setup code, a fixed draw per (code, seed): independent of which other setups exist. """
    out = np.empty(len(codes), dtype=np.int8)
    for k, c in enumerate(codes):
        h = hashlib.sha256(f"{c}|{seed}".encode()).digest()
        out[k] = 1 if h[0] & 1 else -1
    return out


def trigger_proposals(hours: pl.DataFrame, events: pl.DataFrame, cfg: WickConfig, symbol: str,
                      source_id: str) -> tuple[pl.DataFrame, int]:
    """ events: time, side, code -> (proposals, untriggered count).

        Each setup gives at most one proposal. Times are hourly closes (decisions at a bar close);
        the broker fills at the next quote. Stop: the swing extreme of the last `swing_bars` bars
        up to the decision (low for a long, high for a short). """
    h = hours.sort("time")
    ct = h["time"].dt.cast_time_unit("us").dt.epoch("us").to_numpy() + US_PER_HOUR
    hi, lo, cl = (h[c].to_numpy().astype(float) for c in ("mid_high", "mid_low", "mid_close"))
    ev_t = events["time"].dt.cast_time_unit("us").dt.epoch("us").to_numpy()
    rows, missed = [], 0
    for k, (side, code) in enumerate(events.select("side", "code").iter_rows()):
        first = int(np.searchsorted(ct, ev_t[k], side="left"))     # first bar closing at/after the post
        if cfg.trigger == "post":
            # decision at the post itself: the last fully closed bar is first - 1
            dec_i, dec_t = first - 1, int(ev_t[k])
        else:
            last = int(np.searchsorted(ct, ev_t[k] + cfg.window_hours * US_PER_HOUR, side="right"))
            dec_i = None
            for i in range(max(first, cfg.break_bars), min(last, len(ct))):
                ref = hi[i - cfg.break_bars:i].max() if side > 0 else lo[i - cfg.break_bars:i].min()
                if side * cl[i] > side * ref:
                    dec_i = i
                    break
            if dec_i is None:
                missed += 1
                continue
            dec_t = int(ct[dec_i])
        if dec_i < cfg.swing_bars - 1:
            missed += 1
            continue
        win = slice(dec_i - cfg.swing_bars + 1, dec_i + 1)
        stop = float(lo[win].min()) if side > 0 else float(hi[win].max())
        t = datetime.fromtimestamp(dec_t / 1e6, tz=UTC)
        rows.append({"proposal_id": proposal_id(f"{cfg.hash}|{source_id}|{code}", symbol, t), "symbol": symbol,
                     "side": int(side), "time": t, "size": 1.0, "source_id": source_id, "stop_loss": stop,
                     "code": code})
    if not rows:
        return pl.DataFrame(), missed
    df = pl.DataFrame(rows)
    codes = df.select("proposal_id", "code")
    return check_proposals(df.drop("code")).join(codes, on="proposal_id"), missed


def _one_symbol(md: MarketData, setups: pl.DataFrame, cfg: WickConfig,
                progress: Callable[[str], None] | None) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, int]]:
    ev = setups.filter(pl.col("symbol") == md.symbol).select("time", "side", "code").sort("time", "code")
    sources = [(REAL, "wick", ev)]
    codes = ev["code"].to_list()
    for seed in range(cfg.random_seeds):
        sources.append((RANDOM, f"random_side_s{seed}",
                        ev.with_columns(pl.Series("side", random_sides(codes, seed), dtype=pl.Int8))))
    props, missed = [], {}
    for kind, sid, e in sources:
        p, m = trigger_proposals(md.hours, e, cfg, md.symbol, sid)
        missed[sid] = m
        if p.height:
            props.append(p.with_columns(pl.lit(kind).alias("kind")))
    if not props:
        return pl.DataFrame(), pl.DataFrame(), missed
    allp = pl.concat(props, how="vertical")
    sets = []
    for pol in cfg.policy_objects():
        if progress:
            progress(f"{md.symbol}: {pol.name} ({allp.height} proposals)")
        sets.append(run_policy(allp.drop("kind", "code"), md, pol, cfg.broker, record_steps=False))
    eps = EpisodeSet.concat(sets).episodes.join(allp.select("proposal_id", "kind", "code"), on="proposal_id",
                                                 how="left")
    return allp, eps, missed


#!================================================================================(80)
#! results
#!--------------------------------------------------------------------------------(80)
@dataclass
class WickResults:
    cfg: WickConfig
    setups: pl.DataFrame          # symbol, side, time, code, posts (no titles)
    calls: pl.DataFrame           # currency, bias, symbol, time, code, posts
    moves: pl.DataFrame           # test 1: one row per (call, horizon)
    proposals: pl.DataFrame       # test 2: real + random, + kind, code
    episodes: pl.DataFrame        # test 2: one row per (proposal, policy), + kind, code
    info: dict                    # counts: untriggered, skipped, ...

    #!-- tables
    def direction(self) -> pl.DataFrame:
        """ Computed once (the permutations take a moment), then cached. """
        if getattr(self, "_direction", None) is None:
            self._direction = _direction_table(self.moves, self.cfg)
        return self._direction

    def trades(self) -> pl.DataFrame:
        if self.episodes.height == 0:
            return pl.DataFrame()
        return summarize(self.episodes, by=("kind", "policy"))

    def vs_random(self) -> pl.DataFrame:
        """ Per policy: real net R per trade, its week-clustered t, and the random-side seeds:
            mean, and p = (seeds at or above real + 1) / (seeds + 1). """
        if self.episodes.height == 0:
            return pl.DataFrame()
        acc = self.episodes.filter(pl.col("accepted"))
        rows = []
        for pol in acc["policy"].unique(maintain_order=True).to_list():
            e = acc.filter(pl.col("policy") == pol)
            real = e.filter(pl.col("kind") == REAL)
            if real.height == 0:
                continue
            m, _se, t = clustered_mean(real, "net_r")
            seeds = e.filter(pl.col("kind") == RANDOM).group_by("source_id").agg(pl.col("net_r").mean())["net_r"]
            k = int((seeds >= m).sum())
            rows.append({"policy": pol, "real_trades": real.height, "real_r": m, "real_t": t,
                         "random_r": seeds.mean() if seeds.len() else None,
                         "random_sd": seeds.std() if seeds.len() > 1 else None, "seeds": seeds.len(),
                         "edge_r": m - seeds.mean() if seeds.len() else None,
                         "p_seeds": (k + 1) / (seeds.len() + 1) if seeds.len() else None})
        return pl.DataFrame(rows)

    def by_side(self) -> pl.DataFrame:
        if self.episodes.height == 0:
            return pl.DataFrame()
        e = self.episodes.with_columns(pl.when(pl.col("side") > 0).then(pl.lit("long")).otherwise(pl.lit("short"))
                                       .alias("direction"))
        return summarize(e, by=("kind", "policy", "direction"))

    #!-- reading
    def _primary(self) -> dict[str, tuple[float, float] | None]:
        """ The three pre-registered numbers: (estimate, p). """
        d = self.direction()
        out: dict[str, tuple[float, float] | None] = {"D1": None, "I1": None, "T1": None}
        h = max(self.cfg.horizons_hours)
        for key, test in (("D1", PAIR_TEST), ("I1", INDEX_TEST)):
            r = d.filter((pl.col("test") == test) & (pl.col("horizon") == h)) if d.height else d
            if r.height:
                out[key] = (r["mean_z"][0], r["p_perm"][0])
        v = self.vs_random()
        if v.height:
            r = v.filter(pl.col("policy") == self.cfg.primary_policy)
            if r.height and r["p_seeds"][0] is not None:
                out["T1"] = (r["edge_r"][0], r["p_seeds"][0])
        return out

    def conclusions(self) -> list[str]:
        out: list[str] = []
        h = max(self.cfg.horizons_hours)
        names = {"D1": f"pair setups move the called way over {h}h (mean z, shuffled-sides p)",
                 "I1": f"index calls move the called way over {h}h (mean z, shuffled-sides p)",
                 "T1": f"setups traded ({self.cfg.trigger} trigger, {self.cfg.primary_policy}) beat random sides "
                       f"(edge in R per trade, seed p)"}
        for k, v in self._primary().items():
            if v is None:
                out.append(f"{k}: {names[k]}: not available")
            else:
                verdict = "SUPPORTED" if v[0] > 0 and v[1] < 0.05 else "not supported"
                out.append(f"{k}: {names[k]}: {v[0]:+.3f}, p {v[1]:.3f} -> {verdict}")
        d = self.direction()
        if d.height:
            for r in d.iter_rows(named=True):
                out.append(f"{r['test']} {r['horizon']}h: {r['n']} calls, {r['mean_bp']:+.1f} bp, hit rate "
                           f"{r['hit_rate']:.0%}, clustered t {r['t_cluster']:+.2f}")
        bs = self.by_side()
        if bs.height:
            s = bs.filter((pl.col("kind") == REAL) & (pl.col("policy") == self.cfg.primary_policy))
            parts = [f"{r['direction']} {r['net_r']:+.3f} R ({r['trades']})" for r in s.iter_rows(named=True)
                     if r["net_r"] is not None]
            if parts:
                out.append(f"real setups by side under {self.cfg.primary_policy}: " + ", ".join(parts))
        miss = self.info.get("untriggered", {}).get("wick")
        if miss is not None:
            out.append(f"{miss} of {self.info.get('setups_tested', '?')} setups never triggered "
                       f"({self.cfg.trigger}); skipped pairs: {self.info.get('skipped_pairs') or 'none'}")
        v = self.vs_random()
        if v.height:
            r = v.filter(pl.col("policy") == self.cfg.primary_policy)
            if r.height and r["real_t"][0] and math.isfinite(r["real_t"][0]):
                se = abs(r["real_r"][0] / r["real_t"][0])
                out.append(f"power: the real trades' standard error is {se:.3f} R, so only an edge of about "
                           f"{2 * se:.2f} R per trade or more could show; 'not supported' is weak evidence of no edge")
        return out

    def brief(self) -> str:
        from fxtlab.apps.research.trade_manager.common.tools import md_table
        cfg = self.cfg
        neutral = int((self.calls["bias"] == 0).sum()) if self.calls.height else 0
        lines = [f"# manual/p05_wicktator `{cfg.hash}`", "", f"- {cfg.label()}",
                 f"- setups {self.setups.height}, index calls {self.calls.height} (neutral {neutral})",
                 f"- broker `{cfg.broker.hash}`, random seeds {cfg.random_seeds}, permutations {cfg.permutations}",
                 "", "## Reading (pre-registered: D1, I1, T1)", ""]
        lines += [f"- {c}" for c in self.conclusions()]
        for title, df in (("Test 1: direction", self.direction()), ("Test 2: real vs random sides", self.vs_random()),
                          ("Test 2: summary", self.trades().select(
                              "kind", "policy", "trades", "net_r", "t_naive", "hit_rate", "payoff", "cost_bp",
                              "hours_held") if self.episodes.height else pl.DataFrame()),
                          ("Test 2: by side", self.by_side().select(
                              "kind", "policy", "direction", "trades", "net_r", "hit_rate")
                           if self.episodes.height else pl.DataFrame())):
            if df.height:
                lines += ["", f"## {title}", "", md_table(df)]
        return "\n".join(lines) + "\n"

    #!-- io
    def save(self, root: Path) -> Path:
        d = Path(root) / self.cfg.hash
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.json").write_text(json.dumps(self.cfg.model_dump(mode="json"), indent=2))
        for name in ("setups", "calls", "moves", "proposals", "episodes"):
            df = getattr(self, name)
            if df.height:
                df.write_parquet(d / f"{name}.parquet")
        meta = {"hash": self.cfg.hash, "created": datetime.now(UTC).isoformat(timespec="seconds"),
                "label": self.cfg.label(), "info": self.info, "conclusions": self.conclusions()}
        (d / "summary.json").write_text(json.dumps(meta, indent=2, default=str))
        (d / "brief.md").write_text(self.brief())
        return d

    @classmethod
    def load(cls, path: Path) -> WickResults:
        d = Path(path)
        cfg = WickConfig.model_validate(json.loads((d / "config.json").read_text()))

        def rd(n: str) -> pl.DataFrame:
            return pl.read_parquet(d / f"{n}.parquet") if (d / f"{n}.parquet").exists() else pl.DataFrame()
        info = json.loads((d / "summary.json").read_text()).get("info", {})
        return cls(cfg, rd("setups"), rd("calls"), rd("moves"), rd("proposals"), rd("episodes"), info)


#!================================================================================(80)
#! running
#!--------------------------------------------------------------------------------(80)
def _shift(df: pl.DataFrame, cfg: WickConfig) -> pl.DataFrame:
    if not cfg.tz_offset_hours or df.height == 0:
        return df
    return df.with_columns(pl.col("time") + timedelta(hours=cfg.tz_offset_hours))


def _public(setups: pl.DataFrame, calls: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """ What a result keeps: no titles (the export is private). """
    s = setups.select([c for c in ("symbol", "side", "time", "code", "posts") if c in setups.columns])
    c = calls.select([c for c in ("currency", "bias", "symbol", "time", "code", "posts") if c in calls.columns])
    return s, c


def study_years(setups: pl.DataFrame, calls: pl.DataFrame, cfg: WickConfig) -> list[int]:
    """ Years of bars needed: the year before the first call (warmup) through the last call + slack. """
    times = pl.concat([setups.select("time"), calls.select("time")])["time"]
    lo = (times.min() - timedelta(days=cfg.vol_days * 2)).year
    hi = (times.max() + timedelta(hours=max(max(cfg.horizons_hours), cfg.broker.max_hold_bars) + 24 * 14)).year
    yrs = list(range(lo, hi + 1))
    if LOCKBOX_YEAR in yrs:
        raise ValueError(f"the calls need {LOCKBOX_YEAR} (the lockbox year): refusing")
    return yrs


def study_from_data(cfg: WickConfig, setups: pl.DataFrame, calls: pl.DataFrame, closes: pl.DataFrame,
                    markets: Mapping[str, MarketData] | Callable[[str], MarketData | None], *,
                    progress: Callable[[str], None] | None = None) -> WickResults:
    """ closes: wide hourly mid closes (time + one column per pair) for test 1 and the indices.
        markets: {symbol: MarketData} or a loader called one symbol at a time (memory). """
    setups, calls = _shift(setups, cfg), _shift(calls, cfg)
    if progress:
        progress("test 1: direction")
    moves = _direction_moves(cfg, setups, calls, closes)

    get = markets.get if isinstance(markets, Mapping) else markets
    props, eps, untrig, skipped, tested = [], [], {}, [], 0
    for sym in sorted(setups["symbol"].unique().to_list()):
        md = get(sym)
        if md is None:
            skipped.append(sym)
            continue
        tested += setups.filter(pl.col("symbol") == sym).height
        p, e, miss = _one_symbol(md, setups, cfg, progress)
        for k, v in miss.items():
            untrig[k] = untrig.get(k, 0) + v
        if p.height:
            props.append(p)
            eps.append(e)
        del md
    info = {"setups_tested": tested, "skipped_pairs": skipped, "untriggered": untrig,
            "random_untriggered_mean": float(np.mean([v for k, v in untrig.items() if k != "wick"]))
            if len(untrig) > 1 else None}
    s, c = _public(setups, calls)
    return WickResults(cfg, s, c, moves,
                       pl.concat(props, how="vertical") if props else pl.DataFrame(),
                       pl.concat(eps, how="vertical") if eps else pl.DataFrame(), info)


def synthetic_minutes(cfg: WickConfig, symbol: str, years: list[int]) -> pl.DataFrame:
    """ The random walk standing in for `symbol` (plumbing only: cross rates aren't consistent). """
    salt = int(hashlib.sha256(symbol.encode()).hexdigest()[:6], 16)
    start = 130.0 if symbol.endswith("JPY") else 1.2
    return random_walk_minutes(min(years), max(years), seed=cfg.synthetic_seed * 1_000_003 + salt, start=start,
                               vol=start * 4e-5, spread=start * 1e-5)


def run_study(lake: Lake | None, cfg: WickConfig, setups: pl.DataFrame, calls: pl.DataFrame, *,
              progress: Callable[[str], None] | None = None) -> WickResults:
    """ Load hourly closes for every pair (test 1), then each setup pair's minute bars in turn (test 2). """
    years = study_years(_shift(setups, cfg), _shift(calls, cfg), cfg)
    pairs = pairs_for(cfg.index.currencies, [a + b for a in cfg.index.currencies for b in cfg.index.currencies])
    if cfg.data == "synthetic":
        if progress:
            progress(f"synthetic walks {years[0]}-{years[-1]}")
        hours = {p: hourly_from_minutes(synthetic_minutes(cfg, p, years)) for p in pairs}
        closes = (pl.concat([h.select("time", pl.col("mid_close").alias("close"), pl.lit(p).alias("symbol"))
                             for p, h in hours.items()])
                  .pivot(on="symbol", index="time", values="close").sort("time"))

        def get(sym: str) -> MarketData | None:
            return MarketData.from_frames(sym, synthetic_minutes(cfg, sym, years)) if sym in pairs else None
    else:
        if lake is None:
            raise ValueError("a lake is needed when cfg.data == 'lake'")
        if progress:
            progress(f"hourly closes {years[0]}-{years[-1]}")
        closes = load_closes(lake, cfg.index, years, source=cfg.source_name, market=cfg.market)

        def get(sym: str) -> MarketData | None:
            if sym not in closes.columns:
                return None
            if progress:
                progress(f"{sym}: loading minute bars")
            return MarketData.load(lake, sym, years, source=cfg.source_name, market=cfg.market)
    return study_from_data(cfg, setups, calls, closes, get, progress=progress)
