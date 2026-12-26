#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.pipeline.run`

    paths  = PROJECT.paths()                       # runs/<group>/<project>/
    result = run_experiment(spec, paths)           # build what's missing, evaluate, record
    result.evaluation.summary()
    load_run(paths, result.run_id)                 # later, e.g. in a notebook

One run = one trial:

1. **Lockbox** (`lockbox=True`): the strategy's one look is recorded in the global
   ledger *before* anything runs; a second look raises. The evaluation trains on
   the development years the cv's training window allows (all of them for an
   expanding window) and tests the lockbox year only. Needs a `cv` with
   `lockbox_year`.
2. **Record** the run (`running`) with every config by role, in the project's
   `experiments.db`.
3. **Build** each symbol's events → labels → weights and feature groups into the
   group's research root (`runs/<group>/common/data/research/`), reusing anything
   already built; the artifact keys used are recorded.
4. **Evaluate** the (pooled, if several symbols) dataset; predictions go to
   `artifacts/<run_id>/predictions.parquet`, metrics to the registry.
5. **Multiple testing**: `psr`, and `dsr` against every distinct trial in the
   group so far (runs with identical trades count once), stored with the run.
6. `done`, or `failed` with the error (a failed run still counts as a trial).

A spec with `purpose = "control"` (a baseline) is recorded but not counted.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import polars as pl

from fxtlake.core.hashing import content_hash
from fxtlab.research.components.cv import WalkForward
from fxtlab.research.core import BuildResult, DataSource, Research, SymbolKey, build
from fxtlab.research.harness import Evaluation, concat_datasets, daily_pnl, evaluate, load_dataset
from fxtlab.research.harness.stats import deflated_sharpe, moments, psr
from fxtlab.research.registry import LockboxLedger, Registry, group_trials
from fxtlab.research.registry.db import new_run_id

from .plan import Plan, plan
from .spec import ExperimentSpec

__all__ = ["LoadedRun", "RunResult", "load_run", "run_experiment", "trades_hash"]

PREDICTIONS_FILE = "predictions.parquet"


@dataclass(frozen=True)
class RunResult:
    run_id: str
    plan: Plan
    builds: tuple[BuildResult, ...]
    evaluation: Evaluation
    predictions_path: Path
    stats: dict[str, float]


def trades_hash(ev: Evaluation) -> str:
    """ Identity of what a run traded: labels + costs + every (event_id, size) with size > 0. """
    t = ev.predictions.filter(pl.col("size") > 0).select("event_id", "size").sort("event_id")
    return content_hash("Trades@1", {
        "labels": ev.dataset.configs["labels"].config_hash(), "backtest": ev.backtest.config_hash(),
        "trades": [[e, float(s)] for e, s in t.iter_rows()]})


def _code_version() -> str | None:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                check=True, timeout=5).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                               text=True, timeout=5, check=False).stdout.strip()
        return commit + ("+dirty" if dirty else "")
    except Exception:
        return None


def _lockbox_cv(cv) -> WalkForward:
    if not isinstance(cv, WalkForward) or cv.lockbox_year is None:
        raise ValueError("a lockbox run needs cv/walk_forward with lockbox_year set")
    y = cv.lockbox_year
    return WalkForward(first_test_year=y, lockbox_year=y + 1, window=cv.window)


def run_experiment(
    spec: ExperimentSpec,
    paths,
    *,
    source: DataSource | None = None,
    research: Research | None = None,
    lockbox: bool = False,
    notes: str = "",
    rebuild: Literal["if_stale", "always", "never"] = "if_stale",
) -> RunResult:
    """ `paths`: a ProjectPaths (`Project.paths()`): experiments.db, artifacts, the group's research root. """
    if source is None:
        from fxtlab.research.sources import LakeSource
        from fxtlake.services import get_lake
        source = LakeSource(get_lake())
    research = research or Research(paths.research)
    cfg = spec.configs()
    eval_cv = _lockbox_cv(cfg["cv"]) if lockbox else cfg["cv"]
    if lockbox and spec.purpose == "control":
        raise ValueError("a control run can't use the lockbox")

    registry = Registry(paths.experiments_db)
    rid = new_run_id()
    project = paths.project.key
    if lockbox:
        LockboxLedger(paths.lockbox_db).look(spec.strategy_id, run_id=rid, project=project,
                                            lockbox_year=cfg["cv"].lockbox_year)
    registry.start_run(project=project, experiment=spec.name, spec_hash=spec.spec_hash(),
                       strategy_id=spec.strategy_id, symbols=spec.symbols, purpose=spec.purpose,
                       is_lockbox=lockbox, notes=notes, code_version=_code_version(), run_id=rid)
    registry.record_configs(rid, cfg)
    try:
        p = plan(spec, research, source)
        builds, artifact_rows, datasets = [], [], []
        for sym in spec.symbols:
            ds_key = SymbolKey(source=spec.source, market=spec.market, symbol=sym)

            def b(role, c, upstream=None, ds_key=ds_key, sym=sym):
                r = build(c, ds_key, research=research, source=source, upstream=upstream or {},
                          rebuild=rebuild, code_version=_code_version())
                builds.append(r)
                artifact_rows.append((sym, role, r.kind, r.artifact_key, r.status))
                return r

            ev = b("events", cfg["sampler"])
            lab = b("labels", cfg["labeler"], {"events": ev.artifact_key})
            w = b("weights", cfg["weighting"], {"labels": lab.artifact_key})
            feats = [b(f"features.{f.name}", f).artifact_key for f in spec.feature_configs()]
            datasets.append(load_dataset(research, source, ds_key, labels=lab.artifact_key,
                                         weights=w.artifact_key, features=feats,
                                         quote_interval=spec.quote_interval))
        registry.record_artifacts(rid, artifact_rows)
        ds = datasets[0] if len(datasets) == 1 else concat_datasets(datasets)

        evaluation = evaluate(ds, cv=eval_cv, model=cfg["model"], sizer=cfg["sizer"], backtest=cfg["backtest"])
        out = paths.run_dir(rid)
        out.mkdir(parents=True, exist_ok=True)
        pred_path = out / PREDICTIONS_FILE
        evaluation.predictions.write_parquet(pred_path)

        th = trades_hash(evaluation)
        daily = daily_pnl(evaluation.predictions)["net"].to_numpy()
        sr_d = moments(daily)[0]
        stats: dict[str, float] = {"sharpe_daily": sr_d}
        if (v := psr(daily)) is not None:
            stats["psr"] = v
        if spec.purpose == "trial" and not lockbox:
            trials = group_trials(paths).filter(pl.col("run_id") != rid)
            done = trials.filter((pl.col("status") == "done") & pl.col("sharpe_daily").is_not_null())
            by_trades = done.unique("trades_hash", keep="first", maintain_order=True)
            srs = [*by_trades.filter(pl.col("trades_hash") != th)["sharpe_daily"].to_list(), sr_d]
            hashed = trials.filter(pl.col("trades_hash").is_not_null())["trades_hash"].unique().to_list()
            unhashed = trials.filter(pl.col("trades_hash").is_null()).height
            n = len(set(hashed) | {th}) + unhashed
            var = float(np.var(srs, ddof=1)) if len(srs) > 1 else 0.0
            dsr, sr0 = deflated_sharpe(daily, n, var)
            stats |= {"n_trials": float(n), "var_sr_trials": var, "sr0_daily": sr0}
            if dsr is not None:
                stats["dsr"] = dsr
        extra = pl.DataFrame({"fold": [None] * len(stats), "label": [None] * len(stats),
                              "name": list(stats), "value": list(stats.values())},
                             schema=evaluation.metrics.schema)
        registry.log_metrics(rid, pl.concat([evaluation.metrics, extra]))
        registry.finish_run(rid, "done", trades_hash=th)
        return RunResult(rid, p, tuple(builds), evaluation, pred_path, stats)
    except BaseException as exc:
        registry.finish_run(rid, "failed", error=f"{type(exc).__name__}: {exc}")
        raise


@dataclass(frozen=True)
class LoadedRun:
    run_id: str
    record: object
    configs: pl.DataFrame
    artifacts: pl.DataFrame
    metrics: pl.DataFrame
    predictions: pl.DataFrame | None

    def summary(self) -> pl.DataFrame:
        m = self.metrics.with_columns(pl.col("label").fill_null("all"))
        return m.pivot(on="name", index="label", values="value", aggregate_function="first")


def load_run(paths, run_id: str) -> LoadedRun:
    reg = Registry(paths.experiments_db)
    pred = paths.run_dir(run_id) / PREDICTIONS_FILE
    return LoadedRun(run_id, reg.run(run_id), reg.configs(run_id), reg.artifacts(run_id), reg.metrics(run_id),
                     pl.read_parquet(pred) if pred.exists() else None)
