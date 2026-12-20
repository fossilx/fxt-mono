#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.models`

Models learn the labels' target from features at t0. A model is a `model`
component whose implementation is `(FitData, cfg) -> Predictor`; a Predictor
maps a feature matrix to the model's declared `outputs` (e.g. `prob`).

    base.py       ModelConfig, FitData, Predictor, model_inputs
    take_all.py   model/take_all@1   (the weighted base rate: the baseline every model must beat)
    logistic.py   model/logistic@1   (L2 logistic regression, numpy Newton)
    gbm.py        model/gbm@1        (LightGBM, fixed parameters)

To add a model: a module here with a `@component(kind="model", ...)` config
(subclass ModelConfig, set `accepts` / `outputs`) and its implementation.
"""

from .base import FitData, ModelConfig, Predictor, model_inputs
from .gbm import GBMModel
from .logistic import LogisticModel
from .take_all import TakeAllModel

__all__ = ["FitData", "GBMModel", "LogisticModel", "ModelConfig", "Predictor", "TakeAllModel", "model_inputs"]
