"""
`fxtlab.research.components.sizers.rules`: simple rules.

    take_all      size = cap for every event (with take_all model: the strategy itself)
    threshold     size = cap if prob > threshold
    above_prior   size = cap if prob > the training base rate ("better than an average event";
                  no free parameter)
"""

from __future__ import annotations

from typing import ClassVar

import numpy as np
from pydantic import Field

from fxtlab.research.core import component

from .base import SizerConfig

__all__ = ["AbovePriorSizer", "TakeAllSizer", "ThresholdSizer"]


@component(kind="sizer", name="take_all", version=1)
class TakeAllSizer(SizerConfig):
    """ A full position on every event. """


@TakeAllSizer.implementation
def _take_all(preds, prior, cfg):
    return np.full(preds.height, cfg.cap)


@component(kind="sizer", name="threshold", version=1)
class ThresholdSizer(SizerConfig):
    """ A full position when the model's probability is above `threshold`. """
    needs: ClassVar[tuple[str, ...]] = ("prob",)
    threshold: float = Field(0.5, gt=0, lt=1)


@ThresholdSizer.implementation
def _threshold(preds, prior, cfg):
    return np.where(preds["prob"].to_numpy() > cfg.threshold, cfg.cap, 0.0)


@component(kind="sizer", name="above_prior", version=1)
class AbovePriorSizer(SizerConfig):
    """ A full position when the probability beats the training fold's base rate. """
    needs: ClassVar[tuple[str, ...]] = ("prob",)


@AbovePriorSizer.implementation
def _above_prior(preds, prior, cfg):
    return np.where(preds["prob"].to_numpy() > prior, cfg.cap, 0.0)
