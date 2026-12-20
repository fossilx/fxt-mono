#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p01_rule_baselines: the whole study in one call

    res = run_study(lake, cfg)                    # loads bars per symbol, builds proposals, runs every policy
    res = study_from_market({"EURJPY": md}, cfg)   # the same from MarketData you already have (tests, notebook)
    mds = load_markets(cfg, lake)                 # {symbol: MarketData}, from the lake or synthetic per cfg.data
    res.summary()                                 # policy x source kind (real / random)
    res.vs_random()                               # real vs each random seed, per policy
    res.by("year") / res.by("symbol")             # consistency
    res.conclusions()                             # rule-based reading
    path = res.save(results_dir(PROJECT))        # runs/trade_manager/p01_rule_baselines/results/<hash>/
    res = BaselineResults.load(path)

Symbols run one at a time, so only one symbol's minute bars are in memory.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from fxtlake.paths import Lake
from fxtlab.manager.broker import EpisodeSet, run_policy
from fxtlab.manager.market import MarketData, available_years
from fxtlab.manager.metrics import exit_mix, summarize
from fxtlab.manager.testing import random_walk_minutes
from fxtlab.manager.indicators import TF_HOURS, resample
from fxtlab.manager.sources import RandomEntryConfig, build_proposals, random_proposals
from fxtlab.manager.sources.bar import apply_trend_filter, trend_states

from .config import BaselineConfig

__all__ = ["BaselineResults", "run_study", "study_from_market", "symbol_years", "load_markets", "synthetic_market"]

REAL, RANDOM = "real", "random"


#!================================================================================(80)
#! results
#!--------------------------------------------------------------------------------(80)
@dataclass
class BaselineResults:
    cfg: BaselineConfig
    proposals: pl.DataFrame        # every proposal, real and random, + kind
    episodes: pl.DataFrame         # one row per (proposal, policy), + kind
    fills: pl.DataFrame
    steps: pl.DataFrame            # empty unless cfg.keep_steps

    #!-- tables
    def summary(self) -> pl.DataFrame:
        """ policy x kind; random seeds pooled. """
        return summarize(self.episodes, by=("kind", "policy"))

    def by(self, col: str, kind: str = REAL) -> pl.DataFrame:
        """ Per policy and `col` ("year" or "symbol") for one kind. """
        return summarize(self.episodes.filter(pl.col("kind") == kind), by=("policy", col))

    def vs_random(self) -> pl.DataFrame:
        """ Per policy: real net R per trade against each random seed's. `beats` = real is above every seed. """
        per = summarize(self.episodes, by=("kind", "source_id", "policy"))
        real = per.filter(pl.col("kind") == REAL).select("policy", pl.col("net_r").alias("real_r"),
                                                         pl.col("t_naive").alias("real_t"),
                                                         pl.col("trades").alias("real_trades"))
        rnd = (
            per.filter(pl.col("kind") == RANDOM)
            .group_by("policy")
            .agg(pl.col("net_r").mean().alias("random_r"), pl.col("net_r").min().alias("random_min"),
                 pl.col("net_r").max().alias("random_max"), pl.len().alias("seeds"))
        )
        return (
            real.join(rnd, on="policy", how="left")
            .with_columns((pl.col("real_r") - pl.col("random_r")).alias("edge_r"),
                          (pl.col("real_r") > pl.col("random_max")).alias("beats"))
            .sort("real_r", descending=True)
        )

    def exits(self, kind: str = REAL) -> pl.DataFrame:
        return exit_mix(self.episodes.filter(pl.col("kind") == kind))

    #!-- reading
    def conclusions(self) -> list[str]:
        s = self.summary().filter(pl.col("kind") == REAL).sort("net_r", descending=True)
        if s.height == 0:
            return ["no real trades"]
        out: list[str] = []
        best = s.row(0, named=True)
        worst = s.row(s.height - 1, named=True)
        out.append(f"best policy on the real proposals: {best['policy']} at {best['net_r']:+.3f} R per trade "
                   f"({best['trades']} trades, naive t {best['t_naive']:+.2f}, hit rate {best['hit_rate']:.0%}, "
                   f"payoff {best['payoff']:.2f})")
        if best["net_r"] <= 0:
            out.append("no policy makes money on these proposals after costs")
        elif best["t_naive"] < 2:
            out.append("the best policy is positive but not distinguishable from zero (naive t < 2, and trades overlap)")
        spread = best["net_r"] - worst["net_r"]
        line = f"management spread: best minus worst policy = {spread:.3f} R per trade on the real proposals"
        rs = self.summary().filter(pl.col("kind") == RANDOM)["net_r"]
        if rs.len() > 1:
            line += (f", {rs.max() - rs.min():.3f} on the random ones (policies differ in costs and holding time even "
                     f"without information; only a wider spread on the real proposals says management matters)")
        out.append(line)
        vr = self.vs_random()
        if vr["seeds"].drop_nulls().len():
            n_beat = int(vr["beats"].fill_null(False).sum())
            out.append(f"{n_beat} of {vr.height} policies do better on the real proposals than on every random seed "
                       f"({int(vr['seeds'].max())} seeds)")
            # random proposals on a trending pair pay one side (and trailing exits let that side's
            # winners run), so a profit here isn't a simulator leak; leaks are tested on driftless
            # walks (tests/fxt/manager). Report the sides so the drift is visible.
            rnd = self.episodes.filter((pl.col("kind") == RANDOM) & pl.col("accepted") & (pl.col("policy") == best["policy"]))
            if rnd.height:
                lo = rnd.filter(pl.col("side") == 1)["net_r"].mean()
                sh = rnd.filter(pl.col("side") == -1)["net_r"].mean()
                if lo is not None and sh is not None:
                    out.append(f"random proposals under {best['policy']}: longs {lo:+.3f}, shorts {sh:+.3f} R per trade "
                               f"(a gap between the sides is the pair's drift)")
        if not self.cfg.broker.flat_on_weekend and "weekends" in self.episodes.columns:
            e = self.episodes.filter((pl.col("kind") == REAL) & pl.col("accepted") & (pl.col("policy") == best["policy"]))
            held = e.filter(pl.col("weekends") > 0)
            if held.height:
                rest = e.filter(pl.col("weekends") == 0)
                out.append(f"held over a weekend: {held.height / e.height:.0%} of {best['policy']} trades, "
                           f"{held['net_r'].mean():+.3f} R per trade (others {rest['net_r'].mean():+.3f}); "
                           f"worst {held['net_r'].min():+.2f} R. Partly selection (trades still open on Friday are the "
                           f"ones not stopped yet): compare the same proposals run flat by Friday")
        yrs = self.by("year").filter(pl.col("policy") == best["policy"])
        if yrs.height > 1:
            pos = int((yrs["net_r"] > 0).sum())
            out.append(f"{best['policy']} is net positive in {pos} of {yrs.height} years")
        return out

    def brief(self) -> str:
        cfg = self.cfg
        lines = [f"# trade_manager/p01_rule_baselines `{cfg.hash}`", "",
                 f"- {cfg.label()}", f"- source `{cfg.source.hash}`: {cfg.source.model_dump()}",
                 f"- broker `{cfg.broker.hash}`", f"- random seeds: {cfg.random_seeds}", "", "## Reading", ""]
        lines += [f"- {c}" for c in self.conclusions()]
        cols = ["kind", "policy", "trades", "net_r", "t_naive", "hit_rate", "payoff", "cost_bp", "giveback_r",
                "hours_held"]
        lines += ["", "## Summary", "", _md(self.summary().select(cols)), "", "## Real vs random", "",
                  _md(self.vs_random())]
        return "\n".join(lines) + "\n"

    #!-- io
    def save(self, root: Path) -> Path:
        d = Path(root) / self.cfg.hash
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.json").write_text(json.dumps(self.cfg.model_dump(mode="json"), indent=2))
        for name in ("proposals", "episodes", "fills", "steps"):
            df = getattr(self, name)
            if name != "steps" or df.height:
                df.write_parquet(d / f"{name}.parquet")
        meta = {"hash": self.cfg.hash, "created": datetime.now(UTC).isoformat(timespec="seconds"),
                "label": self.cfg.label(), "symbols": list(self.cfg.symbols),
                "years": sorted(self.episodes["time"].dt.year().unique().to_list()),
                "proposals_real": int((self.proposals["kind"] == REAL).sum()), "conclusions": self.conclusions()}
        (d / "summary.json").write_text(json.dumps(meta, indent=2))
        (d / "brief.md").write_text(self.brief())
        return d

    @classmethod
    def load(cls, path: Path) -> BaselineResults:
        d = Path(path)
        cfg = BaselineConfig.model_validate(json.loads((d / "config.json").read_text()))
        steps = pl.read_parquet(d / "steps.parquet") if (d / "steps.parquet").exists() else pl.DataFrame()
        return cls(cfg, pl.read_parquet(d / "proposals.parquet"), pl.read_parquet(d / "episodes.parquet"),
                   pl.read_parquet(d / "fills.parquet"), steps)


def _md(df: pl.DataFrame) -> str:
    def f(v):
        return f"{v:.3f}" if isinstance(v, float) else str(v)
    head = "| " + " | ".join(df.columns) + " |"
    sep = "|" + "---|" * len(df.columns)
    rows = ["| " + " | ".join(f(v) for v in r) + " |" for r in df.iter_rows()]
    return "\n".join([head, sep, *rows])


#!================================================================================(80)
#! running
#!--------------------------------------------------------------------------------(80)
def symbol_years(lake: Lake, cfg: BaselineConfig, symbol: str) -> list[int]:
    have = available_years(lake, symbol, "1MIN", source=cfg.source_name, market=cfg.market)
    return [y for y in have if cfg.keep_year(y)]


def synthetic_market(cfg: BaselineConfig, symbol: str) -> MarketData:
    """ The random walk that stands in for `symbol` when cfg.data == "synthetic". """
    i = cfg.symbols.index(symbol)
    a, b = cfg.synthetic_years
    return MarketData.from_frames(symbol, random_walk_minutes(a, b, seed=cfg.synthetic_seed * 1000 + i))


def load_markets(cfg: BaselineConfig, lake: Lake | None = None) -> dict[str, MarketData]:
    """ Every symbol's MarketData (all at once: fine for a few pairs; run_study goes one at a time). """
    if cfg.data == "synthetic":
        return {s: synthetic_market(cfg, s) for s in cfg.symbols}
    if lake is None:
        raise ValueError("a lake is needed when cfg.data == 'lake'")
    return {s: MarketData.load(lake, s, symbol_years(lake, cfg, s), source=cfg.source_name, market=cfg.market)
            for s in cfg.symbols}


def _random_rate(real: pl.DataFrame, hours: pl.DataFrame, cfg: BaselineConfig, symbol: str) -> float:
    """ Firing rate per bar so the random control ends up about as large as the real proposals,
        after the same exclusions, side restriction and trend filter. """
    src = cfg.source
    bars = (resample(hours, TF_HOURS[src.interval]).select(pl.col("close_time").alias("time"))
            .with_columns(pl.lit(symbol).alias("symbol")).filter(~cfg.excluded()))
    if src.trend_filter == "none":
        passing = float(bars.height)
    else:
        st = trend_states(hours, bars, src)["trend"].fill_null(0)
        want = 1 if src.trend_filter == "with" else -1
        # a bar passes for a side s when trend * s == want; random sides are 50/50 unless the study is one-sided
        passing = float((st * cfg.side_value == want).sum()) if cfg.side_value else 0.5 * float((st != 0).sum())
    return min(1.0, real.height / passing) if passing > 0 else 0.0


def _one_symbol(md: MarketData, cfg: BaselineConfig, progress: Callable[[str], None] | None):
    keep = [y for y in md.hours["time"].dt.year().unique().to_list() if cfg.keep_year(y)]
    hours = md.hours.filter(pl.col("time").dt.year().is_in(keep))
    real = build_proposals(hours, cfg.source, md.symbol).filter(~cfg.excluded()).with_columns(pl.lit(REAL).alias("kind"))
    if cfg.side_value:
        real = real.filter(pl.col("side") == cfg.side_value)
    props = [real]
    rate = _random_rate(real, hours, cfg, md.symbol)
    if rate > 0:
        for seed in range(cfg.random_seeds):
            rc = RandomEntryConfig(rate=rate, seed=seed, atr_bars=cfg.source.atr_bars, stop_atr=cfg.source.stop_atr,
                                   side=cfg.side_value, interval=cfg.source.interval)
            rp = random_proposals(hours, rc, md.symbol).filter(~cfg.excluded())
            if cfg.source.trend_filter != "none":
                keep = apply_trend_filter(hours, rp.select("proposal_id", "time", "side"), cfg.source)["proposal_id"]
                rp = rp.filter(pl.col("proposal_id").is_in(keep.implode()))
            props.append(rp.with_columns(pl.lit(RANDOM).alias("kind")))
    allp = pl.concat(props, how="vertical")
    kinds = allp.select("proposal_id", "kind")
    sets = []
    for pol in cfg.policy_objects():
        if progress:
            progress(f"{md.symbol}: {pol.name}")
        sets.append(run_policy(allp.drop("kind"), md, pol, cfg.broker, record_steps=cfg.keep_steps))
    es = EpisodeSet.concat(sets)
    eps = es.episodes.join(kinds, on="proposal_id", how="left").with_columns(
        pl.col("time").dt.year().alias("year"))
    return allp, eps, es.fills, es.steps


def study_from_market(markets: Mapping[str, MarketData] | Iterable[MarketData], cfg: BaselineConfig, *,
                      progress: Callable[[str], None] | None = None) -> BaselineResults:
    mds = list(markets.values()) if isinstance(markets, Mapping) else list(markets)
    parts = [_one_symbol(md, cfg, progress) for md in mds if md.symbol in cfg.symbols]
    if not parts:
        raise ValueError(f"no market data for {cfg.symbols}")
    return BaselineResults(cfg, *(pl.concat([p[i] for p in parts], how="vertical") for i in range(4)))


def run_study(lake: Lake | None, cfg: BaselineConfig, *,
              progress: Callable[[str], None] | None = None) -> BaselineResults:
    """ Load each symbol's bars (only the years the config keeps), run, free, next symbol.
        With cfg.data == "synthetic" the lake isn't used. """
    parts = []
    for sym in cfg.symbols:
        if cfg.data == "synthetic":
            md = synthetic_market(cfg, sym)
        else:
            if lake is None:
                raise ValueError("a lake is needed when cfg.data == 'lake'")
            yrs = symbol_years(lake, cfg, sym)
            if not yrs:
                raise FileNotFoundError(f"no usable 1MIN years for {sym}")
            if progress:
                progress(f"{sym}: loading {yrs[0]}-{yrs[-1]}")
            md = MarketData.load(lake, sym, yrs, source=cfg.source_name, market=cfg.market)
        parts.append(_one_symbol(md, cfg, progress))
        del md
    return BaselineResults(cfg, *(pl.concat([p[i] for p in parts], how="vertical") for i in range(4)))
