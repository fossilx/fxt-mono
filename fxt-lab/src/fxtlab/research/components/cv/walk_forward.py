#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.cv.walk_forward`

cv/walk_forward@1: one test block per calendar year of t0.

    test year y   usable rows with t0 in year y
    train         usable rows with t0 before year y, inside the training window,
                  whose life ends by the test block's first life_start (purge, on
                  the business clock). With several symbols (a pooled dataset)
                  each symbol is purged against its own test block, since each
                  has its own clock
    window        a `train_window` component: `expanding` (default, every
                  earlier row) or e.g. `{ type = "rolling", years = 2 }`
    lockbox       rows with t0 in lockbox_year or later are never used

The first test year is `first_test_year`, or the first year with at least
`min_train_years` of data before it. A year with no training rows yet (data
starting after `first_test_year`) is skipped.

The window was added after the first recorded runs. Left at `expanding` it's
not in the payload, so configs without a window keep the hash they had.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl
from pydantic import Field, field_serializer, field_validator

from fxtlab.research.components.train_windows import ExpandingWindow, TrainWindowConfig, WindowRows, train_window
from fxtlab.research.core import component

from .base import CVConfig, Fold

__all__ = ["WalkForward"]


@component(kind="cv", name="walk_forward", version=1)
class WalkForward(CVConfig):
    """ Walk-forward with yearly test blocks, purged on the business clock; expanding or rolling training. """

    first_test_year: int | None = Field(None, description="first test year; None = after min_train_years")
    min_train_years: int = Field(1, ge=1, description="years of data before the first test year")
    lockbox_year: int | None = Field(None, description="this year and later are never used")
    window: TrainWindowConfig = Field(default_factory=ExpandingWindow,
                                      description="which earlier rows train each fold (a train_window)")

    @field_validator("window", mode="before")
    @classmethod
    def _resolve_window(cls, v: Any) -> TrainWindowConfig:
        return train_window(v)

    @field_serializer("window")
    def _store_window(self, v: TrainWindowConfig) -> dict[str, Any]:
        return v.stored()

    def payload(self) -> dict[str, Any]:
        p = super().payload()
        if p["window"] == ExpandingWindow().stored():   # the behaviour before windows existed
            del p["window"]
        return p


@WalkForward.implementation
def split(dataset, cfg: WalkForward) -> list[Fold]:
    f = dataset.frame.with_row_index("_pos").with_columns(dataset.usable.alias("_ok"),
                                                         pl.col("t0").dt.year().alias("_year"))
    f = f.filter(pl.col("_ok"))
    if cfg.lockbox_year is not None:
        f = f.filter(pl.col("_year") < cfg.lockbox_year)
    years = sorted(f["_year"].unique().to_list())
    if not years:
        return []
    first = cfg.first_test_year if cfg.first_test_year is not None else years[0] + cfg.min_train_years
    pos, year, t0 = f["_pos"].to_numpy(), f["_year"].to_numpy(), f["t0"].to_numpy()
    start, end = f["life_start"].to_numpy(), f["life_end"].to_numpy()
    sym = f["symbol"].to_numpy()
    folds = []
    for y in (y for y in years if y >= first):
        test = year == y
        window = cfg.window.mask(WindowRows(t0, year, sym, y, t0[test].min()))
        before = (year < y) & window
        tested = np.unique(sym[test])
        keep = before & ~np.isin(sym, tested)        # symbols not in this test year: nothing to leak into
        for s in tested:
            mine = sym == s
            keep |= before & mine & (end <= start[test & mine].min())
        if not keep.any():                           # nothing to train on yet (data starts later)
            continue
        folds.append(Fold(len(folds), str(y), pos[keep], pos[test], int((before & ~keep).sum())))
    return folds
