#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual_studies/p01_breakouts: the whole study in one call

    st = run_study(lake, cfg)                  # loads bars, builds events, runs every analysis
    st = study_from_bars(bars, cfg)            # the same from bars you already have (tests, batch runs)
    st.tests                                   # the hypothesis table (analysis.run_tests)
    res = st.results()                         # StudyResults: summary + tables, ready to save
    res.save(PROJECT.paths().data.dir("results"))
    print(res.brief())                         # markdown for a reader or an LLM

A batch run over pairs and opens is a loop over configs calling run_study and
saving each result; nothing in here depends on the notebook.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import polars as pl

from fxtlake.paths import Lake

from ..common.results import StudyResults
from . import analysis as an
from .config import BreakoutConfig
from .events import EventSet, build_events, load_data

__all__ = ["BreakoutStudy", "run_study", "study_from_bars", "shuffled_dates", "STUDY"]

STUDY = "manual_studies/p01_breakouts"


@dataclass
class BreakoutStudy:
    cfg: BreakoutConfig
    events: EventSet
    frame: pl.DataFrame              # events + split, dir_{w}, str_{w}
    holdout_from: int | None
    conditional: pl.DataFrame
    persistence: pl.DataFrame
    hits: pl.DataFrame
    box: pl.DataFrame
    strategy: pl.DataFrame
    model: an.ModelResult
    tests: pl.DataFrame
    pairs: pl.DataFrame              # cross-symbol consistency (empty with one symbol)

    #!-- headline numbers
    def summary(self) -> dict:
        cfg, fr, t = self.cfg, self.frame, self.tests
        years = sorted(fr["year"].unique().to_list())
        counts = t["verdict"].value_counts().sort("verdict") if t.height else pl.DataFrame()
        out: dict = {
            "label": cfg.label(),
            "open_utc_examples": _utc_examples(cfg),
            "events": fr.height,
            "events_per_symbol": dict(fr.group_by("symbol").len().sort("symbol").iter_rows()),
            "years": f"{years[0]}-{years[-1]}" if years else "",
            "holdout_from": self.holdout_from,
            "dropped": self.events.dropped,
            "median_spread_pips": float(fr["spread_pips"].median()),
            "median_atr_pips": float(fr["atr_pips"].median()),
            "n_tests": t.height,
            "fdr": cfg.fdr,
            "verdicts": dict(counts.iter_rows()) if counts.height else {},
        }
        conf = t.filter(pl.col("verdict") == "confirmed") if t.height else t
        out["confirmed"] = [f"{r['symbol']}: {r['label']} (effect {r['effect_train']:+.3g}, q {r['q_train']:.3g}, "
                            f"holdout {r['effect_test']:+.3g})" for r in conf.head(10).iter_rows(named=True)]
        m = self.model.summary
        if m.height:
            out["model_auc"] = {f"{r['symbol']} {r['features']} {r['split']}": round(r["auc"], 4)
                                for r in m.iter_rows(named=True)}
        s = self.strategy.filter((pl.col("split") == "train") & (pl.col("h") == cfg.model_horizon))
        if s.height:
            best = s.sort(pl.col("mean_gross").abs(), descending=True).row(0, named=True)
            out["largest_follow_gross_train"] = (f"{best['symbol']} pre{best['w']} str={best['str'] or 'all'} "
                                               f"h{best['h']}: {best['mean_net']:+.2f} pips/trade net "
                                               f"(gross {best['mean_gross']:+.2f}, n {best['n']})")
        b = self.box.filter(pl.col("box_size") == "all")
        out["box"] = {f"{r['symbol']} {r['split']}": f"break {r['p_break']:.0%}, follow {r['p_follow']:.0%}, "
                      f"net {r['mean_net_pips']:+.2f} pips" for r in b.iter_rows(named=True)}
        return out

    def conclusions(self, placebo: BreakoutStudy | None = None) -> list[str]:
        """ A rule-based first reading of the results, in plain sentences.

            It only restates what the tables say under fixed rules (BH q, holdout
            sign, years, spread, placebo), so it reads every config the same way.
            A human (or an LLM given `results().brief()`) still has to judge it.
        """
        cfg, t = self.cfg, self.tests
        out: list[str] = []
        n = t.height
        vc = dict(t["verdict"].value_counts().iter_rows()) if n else {}
        conf, holds, fails = vc.get("confirmed", 0), vc.get("holds direction", 0), vc.get("fails holdout", 0)
        out.append(f"{n} hypotheses tested on {self.frame.height} events ({cfg.label()}); "
                   f"{conf + holds + fails} pass BH at q <= {cfg.fdr} on the training years: "
                   f"{conf} confirmed on the holdout, {holds} with the same sign but weak there, {fails} reverse.")
        if self.holdout_from is None:
            out.append("There is only one year of data, so nothing could be checked on a holdout.")
        if placebo is not None:
            pt = placebo.tests.filter(pl.col("uses_pre"))
            pv = dict(pt["verdict"].value_counts().iter_rows())
            fake = pv.get("confirmed", 0) + pv.get("holds direction", 0) + pv.get("fails holdout", 0)
            out.append(f"The shuffled-date placebo passes {fake} of the {pt.height} hypotheses that use the "
                       f"pre-window, at the same q. "
                       + ("The real run finds clearly more than noise does." if conf + holds > 2 * max(fake, 1)
                          else "The real run is not clearly better than noise."))
        for r in t.filter(pl.col("verdict") == "confirmed").head(8).iter_rows(named=True):
            unit = {"agree": "rate above chance", "corr": "rho", "mean": "pips"}[r["kind"]]
            yrs = r["years_same_sign"]
            cost = ""
            if r["covers_spread"] is not None:
                cost = " It covers the spread." if r["covers_spread"] else " It does NOT cover the spread."
            out.append(f"Confirmed: {r['symbol']} {r['label']}: {r['effect_train']:+.3g} {unit} (train), "
                       f"{r['effect_test']:+.3g} (holdout), same sign in {yrs:.0%} of training years.{cost}")
        m = self.model.summary.filter(pl.col("split") == "test") if self.model.summary.height else self.model.summary
        for r in m.iter_rows(named=True):
            verdict = "beats" if r["p"] < 0.05 else "does not beat"
            out.append(f"Model ({r['symbol']}, {r['features']}): holdout AUC {r['auc']:.3f}, "
                       f"which {verdict} shuffled labels (p {r['p']:.2f}).")
        if not conf:
            out.append("Nothing survived every check. Either there is no stable pattern at this open for these "
                       "features, or it is too small for this many days: try other opens, pairs or longer history.")
        return out

    def results(self) -> StudyResults:
        tables = {
            "events": self.frame, "tests": self.tests, "conditional": self.conditional,
            "persistence": self.persistence, "hits": self.hits, "box": self.box, "strategy": self.strategy,
            "model_folds": self.model.folds, "model_summary": self.model.summary, "model_coefs": self.model.coefs,
        }
        if self.pairs.height:
            tables["pairs"] = self.pairs
        cols = ["symbol", "family", "label", "n_train", "effect_train", "q_train", "effect_test", "p_test",
                "years_same_sign", "verdict", "covers_spread"]
        brief = {"tests": cols, "box": None, "model_summary": None}
        if self.pairs.height:
            brief["pairs"] = None
        return StudyResults(study=STUDY, config=self.cfg.model_dump(mode="json"), config_hash=self.cfg.hash,
                            tables={k: v for k, v in tables.items() if v.height}, summary=self.summary(),
                            brief_tables=brief)


def _utc_examples(cfg: BreakoutConfig) -> dict[str, str]:
    from datetime import date
    op = cfg.open_time
    return {d: op.utc(date.fromisoformat(d)).strftime("%H:%M UTC") for d in ("2024-01-15", "2024-07-15")}


#!================================================================================(80)
#! entry points
#!--------------------------------------------------------------------------------(80)
def study_from_bars(bars: Mapping[str, pl.DataFrame], cfg: BreakoutConfig) -> BreakoutStudy:
    ev = build_events(bars, cfg)
    if ev.frame.is_empty():
        raise ValueError(f"no events for {cfg.label()}: dropped {ev.dropped}")
    fr = an.prepare(ev.frame, cfg)
    tests = an.run_tests(fr, cfg)
    return BreakoutStudy(
        cfg=cfg, events=ev, frame=fr,
        holdout_from=an.holdout_year(fr["year"].unique().to_list(), cfg),
        conditional=an.conditional_table(fr, cfg), persistence=an.persistence_table(fr, cfg),
        hits=an.hit_table(fr, cfg), box=an.box_table(fr, cfg), strategy=an.strategy_table(fr, cfg),
        model=an.model_walk_forward(fr, cfg), tests=tests, pairs=an.pair_consistency(tests),
    )


def run_study(lake: Lake, cfg: BreakoutConfig) -> BreakoutStudy:
    return study_from_bars(load_data(lake, cfg), cfg)


def shuffled_dates(st: BreakoutStudy, seed: int = 1) -> BreakoutStudy:
    """ The same study with every symbol's outcomes moved to random other days (a placebo run).

        Pre features stay where they are; the outcome columns and paths are
        permuted together within each symbol. Every "finding" here is noise,
        so the share of non-"not significant" verdicts is the false-positive
        rate the pipeline produces on this data.
    """
    from .events import outcome_columns
    cfg = st.cfg
    rng = np.random.default_rng(seed)
    outs = [c for c in outcome_columns(cfg) if c in st.events.frame.columns]
    parts, paths = [], []
    start = 0
    for sym in st.events.frame["symbol"].unique(maintain_order=True):
        g = st.events.frame.filter(pl.col("symbol") == sym)
        perm = rng.permutation(g.height)
        parts.append(g.with_columns([g[c].gather(perm).alias(c) for c in outs]))
        if st.events.paths is not None:
            paths.append(st.events.paths[start:start + g.height][perm])
        start += g.height
    ev = EventSet(pl.concat(parts), np.vstack(paths) if paths else None, st.events.offsets, st.events.dropped)
    fr = an.prepare(ev.frame, cfg)
    tests = an.run_tests(fr, cfg)
    return BreakoutStudy(cfg=cfg, events=ev, frame=fr, holdout_from=st.holdout_from,
                         conditional=an.conditional_table(fr, cfg), persistence=an.persistence_table(fr, cfg),
                         hits=an.hit_table(fr, cfg), box=an.box_table(fr, cfg), strategy=an.strategy_table(fr, cfg),
                         model=an.model_walk_forward(fr, cfg), tests=tests, pairs=an.pair_consistency(tests))
