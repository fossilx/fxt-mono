#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `trade_manager`: helpers shared by the projects

    fit_predict(xtr, ytr, xte, cfg)     -> (predictions, importance)  gbm (LightGBM, fixed params) or ridge
    md_table(df)                        -> a polars frame as a markdown table (for brief.md files)
    GBMParams                           fixed LightGBM parameters (hashed inside a project's config)

`cfg` is any config with `model` ("gbm" / "ridge"), `gbm` (GBMParams) and `ridge_alpha`.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict

__all__ = ["GBMParams", "fit_predict", "md_table"]


class GBMParams(BaseModel):
    """ Fixed, not tuned: tuning would be more trials on a few thousand trades. """
    model_config = ConfigDict(frozen=True, extra="forbid")
    num_boost_round: int = 150
    learning_rate: float = 0.03
    num_leaves: int = 7
    max_depth: int = 3
    min_data_in_leaf: int = 50
    lambda_l2: float = 5.0
    feature_fraction: float = 0.8
    bagging_fraction: float = 0.8
    seed: int = 42


def fit_predict(xtr: np.ndarray, ytr: np.ndarray, xte: np.ndarray, cfg: Any) -> tuple[np.ndarray, np.ndarray]:
    """ Predictions for xte, and per-feature importance (gbm gain; |standardized coef| for ridge). """
    if cfg.model == "ridge":
        mu, sd = xtr.mean(0), xtr.std(0)
        sd[sd == 0] = 1.0
        z = (xtr - mu) / sd
        ym = ytr.mean()
        a = cfg.ridge_alpha * len(ytr) / 1000.0
        coef = np.linalg.solve(z.T @ z + a * np.eye(z.shape[1]), z.T @ (ytr - ym))
        return ym + ((xte - mu) / sd) @ coef, np.abs(coef)
    import lightgbm as lgb
    g = cfg.gbm
    params = {
        "objective": "regression", "learning_rate": g.learning_rate, "num_leaves": g.num_leaves,
        "max_depth": g.max_depth, "min_data_in_leaf": g.min_data_in_leaf, "lambda_l2": g.lambda_l2,
        "feature_fraction": g.feature_fraction, "bagging_fraction": g.bagging_fraction, "bagging_freq": 1,
        "seed": g.seed, "deterministic": True, "num_threads": 1, "verbose": -1,
    }
    booster = lgb.train(params, lgb.Dataset(xtr, ytr), num_boost_round=g.num_boost_round)
    return booster.predict(xte), booster.feature_importance("gain")


def md_table(df: pl.DataFrame) -> str:
    def f(v):
        return f"{v:.3f}" if isinstance(v, float) else str(v)
    head = "| " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "|" + "---|" * len(df.columns)
    return "\n".join([head, sep, *("| " + " | ".join(f(v) for v in r) + " |" for r in df.iter_rows())])
