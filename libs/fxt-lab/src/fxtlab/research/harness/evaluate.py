#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.harness.evaluate`

    ev = evaluate(ds, cv=WalkForward(first_test_year=2016), model=GBMModel(),
                  sizer=AbovePriorSizer(), backtest=SimpleBacktest())
    ev.metrics                  # long: fold, label, name, value   (fold null = all folds)
    ev.summary()                # one row per fold + "all", wide
    ev.predictions              # one row per out-of-fold event: prob, size, cost, gross, net, ...

Checks before anything runs: the model accepts the labels' target kind, and
the model provides every output the sizer needs. Per fold: fit on the
(purged) training rows, predict the test year, size against the training base
rate. All out-of-fold rows are then run through the backtest together.

The aggregate `auc` is the mean of the per-fold AUCs (pooling ranks across
folds lets base-rate drift between years leak in). Runs in memory: nothing is
recorded (the registry comes with the experiment runner).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl

from fxtlab.research.components.backtests import BacktestConfig
from fxtlab.research.components.cv import CVConfig, Fold
from fxtlab.research.components.models import ModelConfig
from fxtlab.research.components.models.base import fit_data
from fxtlab.research.components.sizers import SizerConfig
from fxtlab.research.core import ComponentError

from .dataset import Dataset
from .metrics import classifier_metrics, trading_metrics

__all__ = ["Evaluation", "evaluate"]

PREDICTION_COLUMNS = ("event_id", "symbol", "strategy_id", "t0", "t1", "side", "target", "ret",
                      "uniqueness", "entry_cost", "exit_cost", "mid_t0")


@dataclass(frozen=True)
class Evaluation:
    dataset: Dataset
    cv: CVConfig
    model: ModelConfig
    sizer: SizerConfig
    backtest: BacktestConfig
    folds: tuple[Fold, ...]
    predictions: pl.DataFrame
    metrics: pl.DataFrame

    @property
    def name(self) -> str:
        return f"{self.model.name} · {self.sizer.name}"

    def summary(self) -> pl.DataFrame:
        """ fold label x metric, wide; the last row is "all". """
        m = self.metrics.with_columns(pl.col("label").fill_null("all"))
        order = [f.label for f in self.folds] + ["all"]
        wide = m.pivot(on="name", index="label", values="value")
        return wide.with_columns(pl.col("label").cast(pl.Enum(order))).sort("label")

    def configs(self) -> dict[str, str]:
        """ role -> config hash for everything that went into this evaluation. """
        roles = {r: c.config_hash() for r, c in self.dataset.configs.items()}
        return roles | {"cv": self.cv.config_hash(), "model": self.model.config_hash(),
                        "sizer": self.sizer.config_hash(), "backtest": self.backtest.config_hash()}


def check_compatible(ds: Dataset, model: ModelConfig, sizer: SizerConfig) -> None:
    if ds.target_kind not in model.accepts:
        raise ComponentError(f"{model.typeid()} accepts {sorted(model.accepts)} targets; the labels' "
                             f"target is {ds.target_kind}")
    if missing := [n for n in sizer.needs if n not in model.outputs]:
        raise ComponentError(f"{sizer.typeid()} needs {missing}, {model.typeid()} outputs {list(model.outputs)}")


def evaluate(ds: Dataset, *, cv: CVConfig, model: ModelConfig, sizer: SizerConfig,
             backtest: BacktestConfig) -> Evaluation:
    check_compatible(ds, model, sizer)
    folds = tuple(cv.folds(ds))
    if not folds:
        raise ValueError("the CV scheme produced no folds (too little data?)")

    parts, metric_rows = [], []
    for fold in folds:
        train = fit_data(ds, fold.train, model)
        test = fit_data(ds, fold.test, model)
        predictor = model.fit(train)
        out = predictor(test.X)
        prior = float(np.average(train.y, weights=train.w)) if len(train.y) else 0.5
        preds = pl.DataFrame({name: out[name] for name in model.outputs})
        size = sizer.size(preds, prior)
        rows = ds.frame[fold.test].select(*PREDICTION_COLUMNS).with_columns(
            pl.lit(fold.index).alias("fold"), pl.lit(fold.label).alias("fold_label"),
            pl.Series("sample_weight", test.w), pl.Series("prior", np.full(len(test.y), prior)),
            *[pl.Series(n, out[n]) for n in model.outputs], pl.Series("size", size))
        parts.append(rows)
        if "prob" in out:
            for name, value in classifier_metrics(test.y, out["prob"], test.w, prior).items():
                metric_rows.append((fold.index, fold.label, f"clf_{name}", value))
        metric_rows.append((fold.index, fold.label, "n_train", float(len(fold.train))))
        metric_rows.append((fold.index, fold.label, "n_purged", float(fold.purged)))

    predictions = backtest.run_trades(pl.concat(parts, how="vertical"))
    for fold in folds:
        for name, value in trading_metrics(predictions.filter(pl.col("fold") == fold.index)).items():
            metric_rows.append((fold.index, fold.label, name, value))
    for name, value in trading_metrics(predictions).items():
        metric_rows.append((None, None, name, value))
    m = pl.DataFrame(metric_rows, schema={"fold": pl.Int64, "label": pl.String, "name": pl.String,
                                          "value": pl.Float64}, orient="row")
    per_fold = m.filter(pl.col("fold").is_not_null() & pl.col("name").str.starts_with("clf_"))
    agg = per_fold.group_by("name").agg(pl.col("value").mean())
    m = pl.concat([m, agg.select(pl.lit(None, pl.Int64).alias("fold"), pl.lit(None, pl.String).alias("label"),
                                 "name", "value")])
    m = pl.concat([m, pl.DataFrame({"fold": [None], "label": [None], "name": ["folds_net_positive"],
                                    "value": [float(sum(
                                        1 for f in folds if predictions.filter(pl.col("fold") == f.index)
                                        ["net"].sum() > 0))]},
                                   schema=m.schema)])
    return Evaluation(ds, cv, model, sizer, backtest, folds, predictions, m)
