"""
`fxtlab.research.components.models.gbm`: model/gbm@1, LightGBM binary classifier.

Parameters are fixed by default and small on purpose: with a few hundred
independent samples a year, every tuning pass is another trial. One thread and
`deterministic`, so a rerun gives identical predictions. Missing values are
left to LightGBM.
"""

from __future__ import annotations

import numpy as np
from pydantic import Field

from fxtlab.research.core import component

from .base import FitData, ModelConfig

__all__ = ["GBMModel"]


@component(kind="model", name="gbm", version=1)
class GBMModel(ModelConfig):
    """ Gradient-boosted trees (LightGBM, binary log loss) with fixed, conservative parameters. """

    rounds: int = Field(200, ge=1)
    learning_rate: float = Field(0.03, gt=0)
    num_leaves: int = Field(7, ge=2)
    max_depth: int = Field(3, ge=1)
    min_data_in_leaf: int = Field(50, ge=1)
    lambda_l2: float = Field(5.0, ge=0)
    feature_fraction: float = Field(0.8, gt=0, le=1)
    bagging_fraction: float = Field(0.8, gt=0, le=1)
    seed: int = 42


@GBMModel.implementation
def fit(data: FitData, cfg: GBMModel):
    import lightgbm as lgb                                   # lazy: only GBM runs need it

    params = {
        "objective": "binary", "learning_rate": cfg.learning_rate, "num_leaves": cfg.num_leaves,
        "max_depth": cfg.max_depth, "min_data_in_leaf": cfg.min_data_in_leaf, "lambda_l2": cfg.lambda_l2,
        "feature_fraction": cfg.feature_fraction, "bagging_fraction": cfg.bagging_fraction,
        "bagging_freq": 1, "seed": cfg.seed, "num_threads": 1, "deterministic": True,
        "force_col_wise": True, "verbosity": -1,
    }
    booster = lgb.train(params, lgb.Dataset(data.X, label=data.y, weight=data.w,
                                            feature_name=list(data.names), free_raw_data=False),
                        num_boost_round=cfg.rounds)

    def predict(M: np.ndarray) -> dict[str, np.ndarray]:
        return {"prob": booster.predict(M)}
    predict.booster = booster  # type: ignore[attr-defined]
    return predict
