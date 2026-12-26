#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p02_policy_bandit: the walk-forward bandit test

    base = load_baseline("86135489dd3e")          # a saved p01 result (or latest_baseline())
    ds   = build_dataset(base, lake)              # one row per proposal: entry features + net R per policy
    res  = run_bandit(ds, BanditConfig(baseline=base.cfg.hash))
    res.summary()       kind x variant: net R per proposal, accept rate, paired diff vs best_fixed (week-clustered t)
    res.by_year()       the same per test year
    res.choices()       which policy each variant picked, how often
    res.references()    hindsight ceilings per kind (best single policy per year, best policy per trade)
    res.importance      which features the models used (gbm gain; a table)
    res.save(results_dir(PROJECT))

Each kind (real proposals, random proposals) gets its own models. If the bandit
beats best_fixed on real proposals only, the entries carry information about how
to manage them; if it does equally well on random ones, the information is in
the market state, which a manager can use whatever the entry.

How the variants are judged:
- `select` (always trades): paired difference vs best_fixed on the same proposals.
- `select_decline`, `gate` (may skip): beating best_fixed is easy when the trades
  lose on average (skipping saves the costs), so that alone means nothing. They're
  judged by the **gap**: under the best_fixed policy, do the proposals they accept
  do better than the ones they decline? A real gap is selection skill; no gap means
  the model is just trading less.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import polars as pl

from fxtlake.paths import Lake
from fxtlab.manager.features import ENTRY_FEATURES, entry_features
from fxtlab.manager.market import HOUR_COLUMNS, load_bars
from fxtlab.manager.metrics import clustered_mean

from ..common import results_dir
from ..common.tools import fit_predict, md_table
from ..p01_rule_baselines import PROJECT as P01
from ..p01_rule_baselines.study import BaselineResults, symbol_years, synthetic_market
from .config import VARIANTS, BanditConfig

__all__ = ["Dataset", "BanditResults", "load_baseline", "latest_baseline", "build_dataset", "run_bandit"]

R_PREFIX = "r:"
DECLINE = "decline"


#!================================================================================(80)
#! inputs
#!--------------------------------------------------------------------------------(80)
def load_baseline(hash_: str, root: Path | None = None) -> BaselineResults:
    d = results_dir(P01, root) / hash_
    if not (d / "config.json").exists():
        raise FileNotFoundError(f"no p01 result {hash_} in {d.parent}")
    return BaselineResults.load(d)


def latest_baseline(root: Path | None = None, data: str = "lake") -> str:
    """ Hash of the newest saved p01 result with the given data source. """
    metas = []
    for p in results_dir(P01, root).glob("*/summary.json"):
        cfg = json.loads((p.parent / "config.json").read_text())
        if cfg.get("data", "lake") == data:
            metas.append(json.loads(p.read_text()))
    if not metas:
        raise FileNotFoundError(f"no saved p01 results with data={data!r}")
    return max(metas, key=lambda m: m["created"])["hash"]


@dataclass
class Dataset:
    baseline: BaselineResults
    policies: list[str]
    rows: pl.DataFrame          # proposal_id, kind, symbol, time, year, end_time, ENTRY_FEATURES (incl. side), r:<policy>...

    @property
    def r_cols(self) -> list[str]:
        return [R_PREFIX + p for p in self.policies]


def build_dataset(base: BaselineResults, lake: Lake | None = None) -> Dataset:
    """ One row per proposal accepted by every policy: entry features + each policy's net R. """
    e = base.episodes.filter(pl.col("accepted"))
    policies = sorted(e["policy"].unique().to_list())
    wide = (
        e.with_columns((R_PREFIX + pl.col("policy")).alias("col"))
        .pivot(on="col", index=["proposal_id", "kind", "symbol", "side", "time"], values="net_r")
        .drop_nulls()
    )
    end = e.group_by("proposal_id").agg(pl.col("exit_time").max().alias("end_time"))
    feats = []
    for sym in base.cfg.symbols:
        if base.cfg.data == "synthetic":
            hours = synthetic_market(base.cfg, sym).hours
        else:
            if lake is None:
                raise ValueError("a lake is needed for a p01 result built from the lake")
            yrs = symbol_years(lake, base.cfg, sym)
            hours = load_bars(lake, sym, "1HOUR", yrs, columns=HOUR_COLUMNS, source=base.cfg.source_name,
                              market=base.cfg.market)
        feats.append(entry_features(hours, base.proposals.filter(pl.col("symbol") == sym),
                                    weekend_close_hour=base.cfg.broker.weekend_close_hour))
    rows = (
        wide.drop("side").join(end, on="proposal_id").join(pl.concat(feats), on="proposal_id", how="inner")
        .with_columns(pl.col("time").dt.year().alias("year"))
        .sort("kind", "time", "proposal_id")
    )
    # `side` is one of ENTRY_FEATURES (as a float); it doubles as the identifier column
    return Dataset(base, policies, rows.select("proposal_id", "kind", "symbol", "time", "year", "end_time",
                                               *ENTRY_FEATURES, *(R_PREFIX + p for p in policies)))


#!================================================================================(80)
#! results
#!--------------------------------------------------------------------------------(80)
@dataclass
class BanditResults:
    cfg: BanditConfig
    decisions: pl.DataFrame     # kind, test_year, proposal_id, time, symbol, side, variant, action, net_r, pred
    folds: pl.DataFrame         # kind, test_year, n_train, n_test, best_fixed, hindsight_single, hindsight_r, oracle_r
    importance: pl.DataFrame    # kind, feature, gain (summed over folds and policies, normalized per kind)

    #!-- tables
    def summary(self) -> pl.DataFrame:
        rows = []
        for (kind, variant), d in self.decisions.group_by("kind", "variant", maintain_order=True):
            base = self.decisions.filter((pl.col("kind") == kind) & (pl.col("variant") == "best_fixed"))
            paired = d.select("proposal_id", "time", "net_r").join(
                base.select("proposal_id", pl.col("net_r").alias("b")), on="proposal_id").with_columns(
                (pl.col("net_r") - pl.col("b")).alias("diff"))
            m, _se, t = clustered_mean(d, "net_r")
            dm, _dse, dt = clustered_mean(paired, "diff")
            yr = d.group_by("test_year").agg(pl.col("net_r").mean().alias("v")).join(
                base.group_by("test_year").agg(pl.col("net_r").mean().alias("b")), on="test_year")
            acc = d.filter(pl.col("action") != DECLINE)
            # selection gap: best_fixed's R on accepted minus on declined proposals
            g = d.select("proposal_id", "time", (pl.col("action") != DECLINE).alias("acc")).join(
                base.select("proposal_id", pl.col("net_r").alias("b")), on="proposal_id")
            n_acc, n_dec = int(g["acc"].sum()), int((~g["acc"]).sum())
            if n_acc >= 20 and n_dec >= 20:
                fa, fd = n_acc / g.height, n_dec / g.height
                # gap = mean(b | acc) - mean(b | dec), as a mean of one per-proposal score (for a clustered se)
                g = g.with_columns(pl.when(pl.col("acc")).then(pl.col("b") / fa).otherwise(-pl.col("b") / fd).alias("z"))
                gap, _gse, gt = clustered_mean(g, "z")
            else:
                gap = gt = None
            rows.append({
                "kind": kind, "variant": variant, "proposals": d.height, "accept_rate": acc.height / d.height,
                "net_r": m, "t_clu": t, "net_r_per_trade": acc["net_r"].mean() if acc.height else None,
                "diff_vs_best_fixed": dm, "t_diff": dt, "gap": gap, "t_gap": gt,
                "years_better": int((yr["v"] > yr["b"] + 1e-12).sum()), "years": yr.height,
            })
        return pl.DataFrame(rows).sort("kind", "variant")

    def by_year(self, kind: str = "real") -> pl.DataFrame:
        return (self.decisions.filter(pl.col("kind") == kind)
                .pivot(on="test_year", index="variant", values="net_r", aggregate_function="mean", sort_columns=True)
                .sort("variant"))

    def choices(self, kind: str = "real") -> pl.DataFrame:
        return (self.decisions.filter(pl.col("kind") == kind).group_by("variant", "action").len()
                .with_columns((pl.col("len") / pl.col("len").sum().over("variant")).alias("share"))
                .pivot(on="action", index="variant", values="share").fill_null(0).sort("variant"))

    def references(self) -> pl.DataFrame:
        """ Per kind: realistic and hindsight numbers side by side (net R per proposal). """
        f = self.folds.with_columns((pl.col("hindsight_r") * pl.col("n_test")).alias("h"),
                                    (pl.col("oracle_r") * pl.col("n_test")).alias("o"))
        refs = f.group_by("kind").agg((pl.col("h").sum() / pl.col("n_test").sum()).alias("hindsight_single_r"),
                                      (pl.col("o").sum() / pl.col("n_test").sum()).alias("oracle_r"))
        s = self.summary().pivot(on="variant", index="kind", values="net_r")
        return s.join(refs, on="kind").sort("kind")

    #!-- reading
    def conclusions(self) -> list[str]:
        s = self.summary()
        out: list[str] = []

        def row(kind: str, variant: str) -> dict | None:
            q = s.filter((pl.col("kind") == kind) & (pl.col("variant") == variant))
            return q.row(0, named=True) if q.height else None

        for kind in self.cfg.kinds:
            bf = row(kind, "best_fixed")
            if bf is None:
                continue
            out.append(f"[{kind}] best fixed policy (chosen on training years): {bf['net_r']:+.3f} R per proposal "
                       f"(t {bf['t_clu']:+.2f}, {bf['proposals']} proposals, {bf['years']} test years)")
            r = row(kind, "select")
            if r is not None:
                verdict = ("better" if r["t_diff"] >= 2 else "worse" if r["t_diff"] <= -2 else
                           "not distinguishable from best_fixed")
                out.append(f"[{kind}] select: {r['net_r']:+.3f} R per proposal, {r['diff_vs_best_fixed']:+.3f} vs "
                           f"best_fixed (paired t {r['t_diff']:+.2f}: {verdict}); better in {r['years_better']} of "
                           f"{r['years']} years")
            for v in ("select_decline", "gate"):
                r = row(kind, v)
                if r is None:
                    continue
                line = (f"[{kind}] {v}: accepts {r['accept_rate']:.0%}, {r['net_r']:+.3f} R per proposal "
                        f"(t {r['t_clu']:+.2f})")
                if r["gap"] is None:
                    line += "; too few accepted or declined proposals to judge selection"
                else:
                    skill = ("selection skill" if r["t_gap"] >= 2 else "accepted do worse" if r["t_gap"] <= -2 else
                             "no selection skill: it trades less, not better")
                    line += (f"; under best_fixed, accepted beat declined by {r['gap']:+.3f} R "
                             f"(t {r['t_gap']:+.2f}: {skill})")
                out.append(line)
        if any((r := row(k, "best_fixed")) is not None and r["net_r"] < 0 for k in self.cfg.kinds):
            out.append("note: when the fixed policy loses on average, declining everything (0 R) beats it; a decline "
                       "variant only shows skill through its accepted-vs-declined gap")
        real, rnd = row("real", "select"), row("random", "select")
        if real and rnd:
            if real["t_diff"] >= 2 and rnd["t_diff"] < 2:
                out.append("policy choice helps on real proposals but not on random ones: the entries carry "
                           "information about how to manage them")
            elif real["t_diff"] >= 2 and rnd["t_diff"] >= 2:
                out.append("policy choice helps on real and random proposals alike: the information is in the market "
                           "state at entry, usable by a manager whatever the entry")
            elif real["t_diff"] < 2 and rnd["t_diff"] < 2:
                out.append("entry features don't pick the policy better than a fixed choice, on real or random "
                           "proposals: no case yet for a learned manager on these inputs")
        return out

    def brief(self) -> str:
        lines = [f"# trade_manager/p02_policy_bandit `{self.cfg.hash}`", "", f"- {self.cfg.label()}",
                 f"- kinds: {', '.join(self.cfg.kinds)}", "", "## Reading", ""]
        lines += [f"- {c}" for c in self.conclusions()]
        lines += ["", "## Summary", "", md_table(self.summary()), "", "## Hindsight references", "", md_table(self.references())]
        for kind in self.cfg.kinds:
            lines += ["", f"## By year ({kind})", "", md_table(self.by_year(kind))]
        return "\n".join(lines) + "\n"

    #!-- io
    def save(self, root: Path) -> Path:
        d = Path(root) / self.cfg.hash
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.json").write_text(json.dumps(self.cfg.model_dump(mode="json"), indent=2))
        for name in ("decisions", "folds", "importance"):
            getattr(self, name).write_parquet(d / f"{name}.parquet")
        meta = {"hash": self.cfg.hash, "created": datetime.now(UTC).isoformat(timespec="seconds"),
                "label": self.cfg.label(), "baseline": self.cfg.baseline, "conclusions": self.conclusions()}
        (d / "summary.json").write_text(json.dumps(meta, indent=2))
        (d / "brief.md").write_text(self.brief())
        return d

    @classmethod
    def load(cls, path: Path) -> BanditResults:
        d = Path(path)
        cfg = BanditConfig.model_validate(json.loads((d / "config.json").read_text()))
        return cls(cfg, *(pl.read_parquet(d / f"{n}.parquet") for n in ("decisions", "folds", "importance")))


#!================================================================================(80)
#! walk-forward
#!--------------------------------------------------------------------------------(80)
def run_bandit(ds: Dataset, cfg: BanditConfig) -> BanditResults:
    pols = ds.policies
    feats = list(ENTRY_FEATURES)
    dec_rows: list[pl.DataFrame] = []
    fold_rows: list[dict] = []
    imp: dict[tuple[str, str], float] = {}
    for kind in cfg.kinds:
        d = ds.rows.filter(pl.col("kind") == kind)
        if d.height == 0:
            continue
        years = sorted(d["year"].unique().to_list())
        first = cfg.first_test_year or (years[cfg.min_train_years] if len(years) > cfg.min_train_years else None)
        if first is None:
            continue
        for y in [y for y in years if y >= first]:
            start = datetime(y, 1, 1, tzinfo=UTC)
            tr = d.filter((pl.col("year") < y) & (pl.col("end_time") < start))
            te = d.filter(pl.col("year") == y)
            if tr["year"].n_unique() < cfg.min_train_years or te.height == 0:
                continue
            xtr, xte = tr.select(feats).to_numpy(), te.select(feats).to_numpy()
            ytr, yte = tr.select(ds.r_cols).to_numpy(), te.select(ds.r_cols).to_numpy()
            pred = np.empty_like(yte)
            for j, p in enumerate(pols):
                pred[:, j], gain = fit_predict(xtr, ytr[:, j], xte, cfg)
                for f, g in zip(feats, gain, strict=True):
                    imp[(kind, f)] = imp.get((kind, f), 0.0) + float(g)
            bf = int(np.argmax(ytr.mean(0)))
            sel = np.argmax(pred, axis=1)
            best_pred = pred[np.arange(len(sel)), sel]
            choices = {
                "best_fixed": np.full(len(te), bf),
                "select": sel,
                "select_decline": np.where(best_pred >= cfg.margin_r, sel, -1),
                "gate": np.where(pred[:, bf] >= cfg.margin_r, bf, -1),
            }
            base = te.select("proposal_id", "time", "symbol", "side")
            for v in VARIANTS:
                c = choices[v]
                idx = np.clip(c, 0, None)
                r = np.where(c >= 0, yte[np.arange(len(c)), idx], 0.0)
                pv = np.where(c >= 0, pred[np.arange(len(c)), idx], best_pred)
                dec_rows.append(base.with_columns(
                    pl.lit(kind).alias("kind"), pl.lit(y).alias("test_year"), pl.lit(v).alias("variant"),
                    pl.Series("action", [pols[i] if i >= 0 else DECLINE for i in c]),
                    pl.Series("net_r", r), pl.Series("pred", pv)))
            hs = int(np.argmax(yte.mean(0)))
            fold_rows.append({"kind": kind, "test_year": y, "n_train": tr.height, "n_test": te.height,
                              "best_fixed": pols[bf], "hindsight_single": pols[hs],
                              "hindsight_r": float(yte.mean(0)[hs]), "oracle_r": float(yte.max(1).mean())})
    if not dec_rows:
        raise ValueError("no test folds: not enough years for min_train_years")
    decisions = pl.concat(dec_rows).select("kind", "test_year", "proposal_id", "time", "symbol", "side", "variant",
                                           "action", "net_r", "pred")
    imp_df = (pl.DataFrame([{"kind": k, "feature": f, "gain": g} for (k, f), g in imp.items()])
              .with_columns((pl.col("gain") / pl.col("gain").sum().over("kind")).alias("gain"))
              .sort("kind", "gain", descending=[False, True]))
    return BanditResults(cfg, decisions, pl.DataFrame(fold_rows), imp_df)
