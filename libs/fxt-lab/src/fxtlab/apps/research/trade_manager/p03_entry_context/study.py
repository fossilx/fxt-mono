#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p03_entry_context: hypotheses, buckets and a walk-forward filter

    base = load_baseline(hash_)                     # a saved p01 result (p02's loader)
    ds   = build_dataset(base, lake, cfg)           # one row per proposal: entry + context features, net R
    res  = run_context(ds, cfg)
    res.hypotheses       H1-H5 per kind: mean net R in groups A and B, difference, week-clustered t
    res.buckets          per feature: net R by quintile (or by value for trend states), per kind
    res.filter_summary   per feature set and kind: accept rate, accepted-vs-declined gap, t
    res.save(results_dir(PROJECT))

Reading the two kinds: an effect on **real** proposals is what a filter on these
entries would use. If the same effect shows on **random** proposals, it comes from
the market state (e.g. "with-trend trades do better whatever the entry"), which is
still usable as a filter but says nothing special about breakouts.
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
from fxtlab.manager.features import CONTEXT_FEATURES, ENTRY_FEATURES, context_features, entry_features
from fxtlab.manager.market import HOUR_COLUMNS, load_bars
from fxtlab.manager.metrics import clustered_mean

from ..common.tools import fit_predict, md_table
from ..p01_rule_baselines.study import BaselineResults, symbol_years, synthetic_market
from .config import FEATURE_SETS, HYPOTHESES, EntryContextConfig, Hypothesis

__all__ = ["Dataset", "ContextResults", "build_dataset", "run_context", "compare_groups", "buckets", "bucket_cuts"]


#!================================================================================(80)
#! dataset
#!--------------------------------------------------------------------------------(80)
@dataclass
class Dataset:
    rows: pl.DataFrame          # proposal_id, kind, symbol, time, year, end_time, ENTRY_FEATURES, CONTEXT_FEATURES, r


def build_dataset(base: BaselineResults, lake: Lake | None, cfg: EntryContextConfig) -> Dataset:
    e = base.episodes.filter(pl.col("accepted") & (pl.col("policy") == cfg.policy))
    if e.height == 0:
        known = sorted(base.episodes["policy"].unique().to_list())
        raise ValueError(f"policy {cfg.policy!r} not in the p01 result (has {known})")
    feats = []
    for sym in base.cfg.symbols:
        if base.cfg.data == "synthetic":
            hours = synthetic_market(base.cfg, sym).hours
        else:
            if lake is None:
                raise ValueError("a lake is needed for a p01 result built from the lake")
            hours = load_bars(lake, sym, "1HOUR", symbol_years(lake, base.cfg, sym), columns=HOUR_COLUMNS,
                              source=base.cfg.source_name, market=base.cfg.market)
        props = base.proposals.filter(pl.col("symbol") == sym)
        x = entry_features(hours, props, weekend_close_hour=base.cfg.broker.weekend_close_hour)
        c = context_features(hours, props, cfg.context)
        feats.append(x.join(c, on="proposal_id", how="inner"))
    rows = (
        e.select("proposal_id", "kind", "symbol", "time", pl.col("exit_time").alias("end_time"),
                 pl.col("net_r").alias("r"))
        .join(pl.concat(feats), on="proposal_id", how="inner")
        .with_columns(pl.col("time").dt.year().alias("year"))
        .select("proposal_id", "kind", "symbol", "time", "year", "end_time", *ENTRY_FEATURES, *CONTEXT_FEATURES, "r")
        .sort("kind", "time", "proposal_id")
    )
    return Dataset(rows)


#!================================================================================(80)
#! hypotheses and buckets
#!--------------------------------------------------------------------------------(80)
def compare_groups(d: pl.DataFrame, h: Hypothesis) -> dict:
    """ Mean r in groups A and B and their difference, with a week-clustered t. """
    f = pl.col(h.feature)
    if h.rule == "eq":
        a, b = f == h.a, f == h.b
    elif h.rule == "ge":
        a, b = f >= h.a, f <= h.b
    else:
        lo, hi = d[h.feature].quantile(1 / 3), d[h.feature].quantile(2 / 3)
        a, b = f >= hi, f <= lo
    g = d.select("time", "r", a.alias("A"), b.alias("B"))
    na, nb = int(g["A"].sum()), int(g["B"].sum())
    out = {"key": h.key, "text": h.text, "n_a": na, "n_b": nb, "r_a": None, "r_b": None, "diff": None, "t": None}
    if na < 30 or nb < 30:
        return out
    fa, fb = na / g.height, nb / g.height
    g = g.with_columns(pl.when(pl.col("A")).then(pl.col("r") / fa).when(pl.col("B")).then(-pl.col("r") / fb)
                       .otherwise(0.0).alias("z"))
    diff, _se, t = clustered_mean(g, "z")
    return out | {"r_a": float(g.filter(pl.col("A"))["r"].mean()), "r_b": float(g.filter(pl.col("B"))["r"].mean()),
                  "diff": diff, "t": t}


def bucket_cuts(d: pl.DataFrame, feature: str, q: int = 5) -> list[float] | None:
    """ Quantile cut points of `feature` in d (None = few distinct values: bucket by value). """
    if d[feature].n_unique() <= 10:
        return None
    return sorted({float(d[feature].quantile(i / q)) for i in range(1, q)})


def buckets(d: pl.DataFrame, feature: str, q: int = 5, cuts: list[float] | None = None) -> pl.DataFrame:
    """ bucket, lo, hi, n, net_r: by value for features with <= 10 values, else by quantile. Pass `cuts`
        (from bucket_cuts on another frame) so several frames share the same buckets. """
    cuts = cuts if cuts is not None else bucket_cuts(d, feature, q)
    if cuts is None:
        return (d.group_by(pl.col(feature).alias("bucket")).agg(pl.col(feature).min().alias("lo"),
                                                                pl.col(feature).max().alias("hi"), pl.len().alias("n"),
                                                                pl.col("r").mean().alias("net_r"))
                .with_columns(pl.col("bucket").cast(pl.String)).sort("lo"))
    # bucket i holds cuts[i-1] < x <= cuts[i]
    idx = np.digitize(d[feature].to_numpy(), np.array(cuts), right=True)
    return (d.with_columns(pl.Series("bucket", [f"q{i + 1}" for i in idx]))
            .group_by("bucket").agg(pl.col(feature).min().alias("lo"), pl.col(feature).max().alias("hi"),
                                    pl.len().alias("n"), pl.col("r").mean().alias("net_r"))
            .sort("lo"))


#!================================================================================(80)
#! results
#!--------------------------------------------------------------------------------(80)
@dataclass
class ContextResults:
    cfg: EntryContextConfig
    hypotheses: pl.DataFrame     # kind, key, text, n_a, n_b, r_a, r_b, diff, t
    buckets: pl.DataFrame        # kind, feature, bucket, lo, hi, n, net_r
    decisions: pl.DataFrame      # feature_set, kind, test_year, proposal_id, time, accept, pred, r
    importance: pl.DataFrame     # feature_set, kind, feature, gain (normalized)

    def filter_summary(self) -> pl.DataFrame:
        rows = []
        for (fs, kind), d in self.decisions.group_by("feature_set", "kind", maintain_order=True):
            n_acc = int(d["accept"].sum())
            n_dec = d.height - n_acc
            row = {"feature_set": fs, "kind": kind, "proposals": d.height, "accept_rate": n_acc / d.height,
                   "r_all": float(d["r"].mean()), "r_accepted": float(d.filter(pl.col("accept"))["r"].mean())
                   if n_acc else None, "r_declined": float(d.filter(~pl.col("accept"))["r"].mean()) if n_dec else None,
                   "t_accepted": None, "gap": None, "t_gap": None, "years_gap_positive": None}
            if n_acc >= 20:
                row["t_accepted"] = clustered_mean(d.filter(pl.col("accept")), "r")[2]
            if n_acc >= 20 and n_dec >= 20:
                fa, fd = n_acc / d.height, n_dec / d.height
                z = d.with_columns(pl.when(pl.col("accept")).then(pl.col("r") / fa).otherwise(-pl.col("r") / fd)
                                   .alias("z"))
                row["gap"], _se, row["t_gap"] = clustered_mean(z, "z")
                yg = (d.group_by("test_year").agg(
                    (pl.col("r").filter(pl.col("accept")).mean() - pl.col("r").filter(~pl.col("accept")).mean())
                    .alias("g")))
                row["years_gap_positive"] = f"{int((yg['g'] > 0).sum())}/{yg.height}"
            rows.append(row)
        return pl.DataFrame(rows).sort("kind", "feature_set")

    def conclusions(self) -> list[str]:
        out: list[str] = []
        for kind in self.cfg.kinds:
            h = self.hypotheses.filter(pl.col("kind") == kind)
            for r in h.iter_rows(named=True):
                if r["t"] is None:
                    out.append(f"[{kind}] {r['key']} {r['text']}: too few proposals in a group")
                    continue
                verdict = "supported" if r["t"] >= 2 else "reversed" if r["t"] <= -2 else "no clear difference"
                out.append(f"[{kind}] {r['key']} {r['text']}: {r['r_a']:+.3f} vs {r['r_b']:+.3f} R "
                           f"(diff {r['diff']:+.3f}, t {r['t']:+.2f}: {verdict}; n {r['n_a']} / {r['n_b']})")
        fsum = self.filter_summary()
        for kind in self.cfg.kinds:
            q = {r["feature_set"]: r for r in fsum.filter(pl.col("kind") == kind).iter_rows(named=True)}
            for fs in FEATURE_SETS:
                r = q.get(fs)
                if r is None:
                    continue
                if r["gap"] is None:
                    out.append(f"[{kind}] filter on {fs}: accepts {r['accept_rate']:.0%}; too few accepted or declined "
                               f"to judge")
                    continue
                skill = "selection skill" if r["t_gap"] >= 2 else "no selection skill"
                out.append(f"[{kind}] filter on {fs}: accepts {r['accept_rate']:.0%}, accepted {r['r_accepted']:+.3f} "
                           f"(t {r['t_accepted']:+.2f}) vs declined {r['r_declined']:+.3f} R (gap {r['gap']:+.3f}, "
                           f"t {r['t_gap']:+.2f}: {skill}; gap positive in {r['years_gap_positive']} years)")
            if all(fs in q and q[fs]["gap"] is not None for fs in FEATURE_SETS):
                d = q["entry+context"]["gap"] - q["entry"]["gap"]
                out.append(f"[{kind}] adding the context features changes the filter's gap by {d:+.3f} R")
        out.append("H1 came partly from looking at p01's six pairs: on those pairs it's a development result; it "
                   "counts as evidence only on the confirmation pairs (README)")
        return out

    def brief(self) -> str:
        lines = [f"# trade_manager/p03_entry_context `{self.cfg.hash}`", "", f"- {self.cfg.label()}",
                 f"- context `{self.cfg.context.hash}`", "", "## Reading", ""]
        lines += [f"- {c}" for c in self.conclusions()]
        lines += ["", "## Hypotheses", "", md_table(self.hypotheses), "", "## Filter", "", md_table(self.filter_summary())]
        return "\n".join(lines) + "\n"

    def save(self, root: Path) -> Path:
        d = Path(root) / self.cfg.hash
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.json").write_text(json.dumps(self.cfg.model_dump(mode="json"), indent=2))
        for name in ("hypotheses", "buckets", "decisions", "importance"):
            getattr(self, name).write_parquet(d / f"{name}.parquet")
        meta = {"hash": self.cfg.hash, "created": datetime.now(UTC).isoformat(timespec="seconds"),
                "label": self.cfg.label(), "baseline": self.cfg.baseline, "conclusions": self.conclusions()}
        (d / "summary.json").write_text(json.dumps(meta, indent=2))
        (d / "brief.md").write_text(self.brief())
        return d

    @classmethod
    def load(cls, path: Path) -> ContextResults:
        d = Path(path)
        cfg = EntryContextConfig.model_validate(json.loads((d / "config.json").read_text()))
        return cls(cfg, *(pl.read_parquet(d / f"{n}.parquet") for n in ("hypotheses", "buckets", "decisions",
                                                                         "importance")))


#!================================================================================(80)
#! run
#!--------------------------------------------------------------------------------(80)
def _features(fs: str) -> list[str]:
    return list(ENTRY_FEATURES) + (list(CONTEXT_FEATURES) if fs == "entry+context" else [])


def run_context(ds: Dataset, cfg: EntryContextConfig) -> ContextResults:
    hyp, bkt, dec, imp = [], [], [], []
    # buckets: cut points from the real proposals, shared by every kind, so their rows line up
    ref = ds.rows.filter(pl.col("kind") == "real")
    ref = ref if ref.height else ds.rows
    cuts = {f: bucket_cuts(ref, f) for f in CONTEXT_FEATURES}
    for kind in cfg.kinds:
        d = ds.rows.filter(pl.col("kind") == kind)
        if d.height == 0:
            continue
        hyp += [{"kind": kind} | compare_groups(d, h) for h in HYPOTHESES]
        for f in CONTEXT_FEATURES:
            bkt.append(buckets(d, f, cuts=cuts[f]).with_columns(pl.lit(kind).alias("kind"), pl.lit(f).alias("feature")))
        years = sorted(d["year"].unique().to_list())
        first = cfg.first_test_year or (years[cfg.min_train_years] if len(years) > cfg.min_train_years else None)
        if first is None:
            continue
        for fs in FEATURE_SETS:
            cols = _features(fs)
            gain = np.zeros(len(cols))
            for y in [y for y in years if y >= first]:
                tr = d.filter((pl.col("year") < y) & (pl.col("end_time") < datetime(y, 1, 1, tzinfo=UTC)))
                te = d.filter(pl.col("year") == y)
                if tr["year"].n_unique() < cfg.min_train_years or te.height == 0:
                    continue
                pred, g = fit_predict(tr.select(cols).to_numpy(), tr["r"].to_numpy(), te.select(cols).to_numpy(), cfg)
                gain += g
                dec.append(te.select("proposal_id", "time", "r").with_columns(
                    pl.lit(fs).alias("feature_set"), pl.lit(kind).alias("kind"), pl.lit(y).alias("test_year"),
                    pl.Series("pred", pred), pl.Series("accept", pred >= cfg.margin_r)))
            tot = gain.sum() or 1.0
            imp.append(pl.DataFrame({"feature": cols, "gain": gain / tot}).with_columns(
                pl.lit(fs).alias("feature_set"), pl.lit(kind).alias("kind")))
    if not hyp:
        raise ValueError("no proposals")
    decisions = (pl.concat(dec).select("feature_set", "kind", "test_year", "proposal_id", "time", "accept", "pred", "r")
                 if dec else pl.DataFrame(schema={"feature_set": pl.String, "kind": pl.String, "test_year": pl.Int32,
                                                  "proposal_id": pl.String, "time": pl.Datetime("us", "UTC"),
                                                  "accept": pl.Boolean, "pred": pl.Float64, "r": pl.Float64}))
    importance = (pl.concat(imp).select("feature_set", "kind", "feature", "gain")
                  .sort("feature_set", "kind", "gain", descending=[False, False, True]) if imp else pl.DataFrame())
    return ContextResults(cfg, pl.DataFrame(hyp), pl.concat(bkt).select("kind", "feature", "bucket", "lo", "hi", "n",
                                                                        "net_r"),
                          decisions, importance)
