"""
`fxtlab.research.components.sizers`

Sizers turn a model's outputs into position sizes. A sizer is a `sizer`
component whose implementation is `(predictions, prior, cfg) -> sizes`, where
`prior` is the training fold's weighted base rate. `needs` lists the model
outputs it reads; the harness checks the model provides them.

    base.py    SizerConfig
    rules.py   sizer/take_all@1, sizer/threshold@1, sizer/above_prior@1
"""

from .base import SizerConfig
from .rules import AbovePriorSizer, TakeAllSizer, ThresholdSizer

__all__ = ["AbovePriorSizer", "SizerConfig", "TakeAllSizer", "ThresholdSizer"]
