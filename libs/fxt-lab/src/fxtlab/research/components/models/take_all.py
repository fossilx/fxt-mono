"""
`fxtlab.research.components.models.take_all`: model/take_all@1, the weighted base rate.
"""

from __future__ import annotations

import numpy as np

from fxtlab.research.core import component

from .base import FitData, ModelConfig

__all__ = ["TakeAllModel"]


@component(kind="model", name="take_all", version=1)
class TakeAllModel(ModelConfig):
    """ Every event gets the training fold's weighted base rate: no information, the baseline. """


@TakeAllModel.implementation
def fit(data: FitData, cfg: TakeAllModel):
    p = float(np.average(data.y, weights=data.w)) if len(data.y) else 0.5
    return lambda X: {"prob": np.full(len(X), p)}
