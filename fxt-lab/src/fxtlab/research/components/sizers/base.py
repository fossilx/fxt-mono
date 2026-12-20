"""
`fxtlab.research.components.sizers.base`
"""

from __future__ import annotations

from typing import ClassVar

import numpy as np
import polars as pl
from pydantic import Field

from fxtlab.research.core import ComponentConfig

__all__ = ["SizerConfig"]


class SizerConfig(ComponentConfig):
    """ Unregistered base for sizers. """
    needs: ClassVar[tuple[str, ...]] = ()

    cap: float = Field(1.0, gt=0, description="size of a full position")

    def size(self, predictions: pl.DataFrame, prior: float) -> np.ndarray:
        out = np.asarray(self.call(predictions, prior), dtype=np.float64)
        if out.shape != (predictions.height,) or (out < 0).any() or (out > self.cap + 1e-12).any():
            raise ValueError(f"{self.typeid()}: sizes must be one per row, in [0, cap]")
        return out
