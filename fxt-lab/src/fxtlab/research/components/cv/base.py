#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.cv.base`

A fold holds row positions into `Dataset.frame` (only usable rows: label ok and
weighted). Purging works on the business clock (`life_start` / `life_end` from
the weights), so a training label whose life reaches into the test block is
dropped however many weekends lie in between.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from fxtlab.research.core import ComponentConfig

if TYPE_CHECKING:
    from fxtlab.research.harness.dataset import Dataset

__all__ = ["CVConfig", "Fold"]


@dataclass(frozen=True)
class Fold:
    index: int
    label: str                  # e.g. "2021"
    train: np.ndarray           # row positions in Dataset.frame
    test: np.ndarray
    purged: int = 0             # training rows dropped because their life reached the test block

    def __repr__(self) -> str:
        return f"Fold({self.index}, {self.label}: train {len(self.train)}, test {len(self.test)}, purged {self.purged})"


class CVConfig(ComponentConfig):
    """ Unregistered base for CV schemes. """

    def folds(self, dataset: Dataset) -> list[Fold]:
        return self.call(dataset)
