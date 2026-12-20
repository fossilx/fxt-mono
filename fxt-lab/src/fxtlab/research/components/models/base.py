#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.models.base`

Model inputs (`model_inputs`): the dataset's feature columns, with **signed**
features entered as `side × value` when `side_inputs = "aligned"` (labels are
side-adjusted, so "price ran up before a long" and "before a short" must look
different), plus a `side` column. Missing values stay NaN; each model decides
how to handle them. A pooled dataset (several symbols) adds one 0/1 column per
symbol after the first (alphabetical), `symbol=<SYMBOL>`, so a model can learn
a per-pair level while sharing everything else.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Literal

import numpy as np
import polars as pl
from pydantic import Field

from fxtlab.research.core import ComponentConfig

if TYPE_CHECKING:
    from fxtlab.research.harness.dataset import Dataset

__all__ = ["FitData", "ModelConfig", "Predictor", "model_inputs"]

#: a fitted model: feature matrix -> {output name: values}
Predictor = Callable[[np.ndarray], dict[str, np.ndarray]]


@dataclass(frozen=True)
class FitData:
    X: np.ndarray            # rows x inputs (float, NaN = missing)
    y: np.ndarray            # target
    w: np.ndarray            # sample weight (ones when sample_weight = "none")
    names: tuple[str, ...]   # input column names
    classes: tuple[str, ...] = ()


class ModelConfig(ComponentConfig):
    """ Unregistered base for models. """
    accepts: ClassVar[frozenset[str]] = frozenset({"binary"})
    outputs: ClassVar[tuple[str, ...]] = ("prob",)

    sample_weight: Literal["weight", "weight_uniq", "none"] = Field(
        "weight", description="which weights column to train with")
    side_inputs: Literal["aligned", "none"] = Field("aligned", description="signed features as side x value")

    def fit(self, data: FitData) -> Predictor:
        return self.call(data)


def model_inputs(dataset: Dataset, rows: np.ndarray, cfg: ModelConfig) -> tuple[np.ndarray, tuple[str, ...]]:
    f = dataset.frame[rows]
    cols, names = [], []
    side = f["side"].cast(pl.Float64).to_numpy()
    for name in dataset.features:
        v = f[name].cast(pl.Float64).fill_null(np.nan).to_numpy()
        if cfg.side_inputs == "aligned" and name in dataset.signed:
            v = v * side
        cols.append(v)
        names.append(name)
    cols.append(side)
    names.append("side")
    for s in dataset.symbols[1:]:
        cols.append((f["symbol"] == s).cast(pl.Float64).to_numpy())
        names.append(f"symbol={s}")
    X = np.column_stack(cols) if cols else np.zeros((len(rows), 0))
    return X.astype(np.float64), tuple(names)


def fit_data(dataset: Dataset, rows: np.ndarray, cfg: ModelConfig) -> FitData:
    X, names = model_inputs(dataset, rows, cfg)
    f = dataset.frame[rows]
    y = f["target"].cast(pl.Float64).to_numpy()
    w = np.ones(len(rows)) if cfg.sample_weight == "none" else f[cfg.sample_weight].to_numpy()
    return FitData(X, y, w, names, dataset.classes)
