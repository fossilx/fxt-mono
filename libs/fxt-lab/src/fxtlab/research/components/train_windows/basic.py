#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.train_windows.basic`: expanding and rolling windows.
"""

from __future__ import annotations

import numpy as np
from pydantic import Field

from fxtlab.research.core import component

from .base import TrainWindowConfig, WindowRows

__all__ = ["ExpandingWindow", "RollingWindow"]


@component(kind="train_window", name="expanding", version=1)
class ExpandingWindow(TrainWindowConfig):
    """ Every earlier row: each fold trains on more years than the one before. """


@ExpandingWindow.implementation
def expanding(rows: WindowRows, cfg: ExpandingWindow) -> np.ndarray:
    return np.ones(rows.year.shape, dtype=bool)


@component(kind="train_window", name="rolling", version=1)
class RollingWindow(TrainWindowConfig):
    """ A fixed length: the `years` calendar years before the test year. Folds near the
        start of the data get what there is. """

    years: int = Field(ge=1, description="calendar years of training data before the test year")


@RollingWindow.implementation
def rolling(rows: WindowRows, cfg: RollingWindow) -> np.ndarray:
    return rows.year >= rows.test_year - cfg.years
