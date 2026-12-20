#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.weightings.base`

What every weighting shares: the `weights` table contract, the base config and
the business clock.

    weights (core columns, in order; extras follow; one file per symbol, all years)
        event_id     str
        symbol       str                                                    builder
        t0           datetime       the label's start
        life_start   f64?           position of t0 on the business clock
        life_end     f64?           position of the label's end on the business clock
        uniqueness   f64?           (0, 1]
        weight       f64?           the weighting's main sample weight, mean 1 over weighted rows
        weight_uniq  f64?           uniqueness alone, rescaled to mean 1

Weights read only `t0`, `t1`, `status` (and `ret`) from the labels, so they work
for any labeler. Insufficient labels aren't training examples: their weight
columns are null. Weights aren't split by year: overlap crosses year boundaries,
so they're computed over a symbol's whole label set.

**Business clock**: positions counted in bars of `clock_interval` that exist.
A time inside a bar `[open, open + width)` sits at `index + fraction`; a time in
a closed stretch (weekend, holiday, missing bar) sits at the start of the next
bar, so closed time counts as nothing. Purging (harness) compares these
positions, so it never confuses a weekend with trading time.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import timedelta

import numpy as np
import polars as pl
from pydantic import Field, field_validator

from fxtlake.derived.bars import INTERVALS
from fxtlab.research.core import (
    Bars,
    BuildContext,
    Column,
    ComponentConfig,
    InputDecl,
    Inputs,
    Kind,
    TableContract,
    Upstream,
)

__all__ = ["WEIGHTS", "WeightingConfig", "business_coord"]


#!================================================================================(80)
#! contract
#!--------------------------------------------------------------------------------(80)
def _mean_one(col: str):
    def check(df: pl.DataFrame) -> bool | str:
        v = df[col].drop_nulls()
        if v.len() == 0:
            return ""
        bad = v.len() - v.filter(v.is_finite() & (v >= 0)).len()
        if bad:
            return f"{bad} {col} values not finite and >= 0"
        return "" if abs(v.mean() - 1.0) < 1e-9 else f"{col} mean {v.mean():.6f} != 1"
    return check


def _uniqueness_range(df: pl.DataFrame) -> bool | str:
    u = df["uniqueness"].drop_nulls()
    bad = u.len() - u.filter((u > 0) & (u <= 1 + 1e-12)).len()
    return "" if bad == 0 else f"{bad} uniqueness values outside (0, 1]"


def _nulls_together(df: pl.DataFrame) -> bool | str:
    cols = ["life_start", "life_end", "uniqueness", "weight", "weight_uniq"]
    nulls = df.select(pl.sum_horizontal(pl.col(c).is_null().cast(pl.Int8) for c in cols).alias("n"))["n"]
    bad = nulls.filter((nulls != 0) & (nulls != len(cols))).len()
    return "" if bad == 0 else f"{bad} rows with only some weight columns null"


WEIGHTS = TableContract(
    name="weights",
    columns=(
        Column("event_id", pl.String),
        Column("symbol", pl.String),
        Column("t0", pl.Datetime),
        Column("life_start", pl.Float64, nullable=True, description="t0 on the business clock"),
        Column("life_end", pl.Float64, nullable=True, description="label end on the business clock"),
        Column("uniqueness", pl.Float64, nullable=True, description="(0, 1]"),
        Column("weight", pl.Float64, nullable=True, description="main sample weight, mean 1"),
        Column("weight_uniq", pl.Float64, nullable=True, description="uniqueness rescaled to mean 1"),
    ),
    builder_columns=("symbol",),
    key=("event_id",),
    sort=("t0", "event_id"),
    time_column="t0",
    partition_by_year=False,
    checks=(
        ("weight finite, >= 0, mean 1", _mean_one("weight")),
        ("weight_uniq finite, >= 0, mean 1", _mean_one("weight_uniq")),
        ("uniqueness in (0, 1]", _uniqueness_range),
        ("weight columns null together", _nulls_together),
        ("life_end > life_start", lambda df: df.filter(pl.col("life_end") <= pl.col("life_start")).height == 0),
    ),
)


#!================================================================================(80)
#! business clock
#!--------------------------------------------------------------------------------(80)
def business_coord(times: pl.Series, bar_open: pl.Series, width: timedelta) -> np.ndarray:
    """ Position of each time on the clock of bars that exist (see module doc).
        `bar_open` sorted, unique. Null times -> NaN. """
    opens = bar_open.dt.replace_time_zone(None).to_numpy().astype("datetime64[us]").astype(np.int64)
    t = times.dt.replace_time_zone(None).to_numpy().astype("datetime64[us]")
    missing = np.isnat(t)
    ti = np.where(missing, 0, t.astype(np.int64))
    w = width // timedelta(microseconds=1)
    k = np.searchsorted(opens, ti, side="right") - 1
    inside = (k >= 0) & (ti < np.where(k >= 0, opens[np.clip(k, 0, None)], 0) + w)
    frac = np.where(inside, (ti - opens[np.clip(k, 0, None)]) / w, 0.0)
    pos = np.where(inside, k + frac, k + 1).astype(np.float64)
    pos[missing] = np.nan
    return pos


#!================================================================================(80)
#! base config
#!--------------------------------------------------------------------------------(80)
class WeightingConfig(ComponentConfig):
    """ Unregistered base for weightings. """
    contract = WEIGHTS

    clock_interval: str = Field("1HOUR", description="bars that define the business clock")

    @field_validator("clock_interval")
    @classmethod
    def _known_interval(cls, v: str) -> str:
        if v not in INTERVALS:
            raise ValueError(f"unknown bar interval {v!r}; known: {', '.join(INTERVALS)}")
        return v

    @property
    def clock_width(self) -> timedelta:
        return timedelta(seconds=INTERVALS[self.clock_interval].seconds)

    def requires(self) -> tuple[InputDecl, ...]:
        return (Upstream("labels", Kind.LABELER), Bars(self.clock_interval, ("time",)))

    def clock(self, inputs: Inputs) -> pl.Series:
        """ Sorted bar open times of the business clock. """
        return inputs.bars(self.clock_interval)["time"].unique().sort()

    def finalize(self, df: pl.DataFrame, ctx: BuildContext) -> pl.DataFrame:
        return df.with_columns(pl.lit(ctx.symbol, dtype=pl.String).alias("symbol"))


def rescale_mean_one(values: np.ndarray) -> np.ndarray:
    """ values / mean over the finite entries (NaN stays NaN); all-zero stays zero. """
    ok = np.isfinite(values)
    if not ok.any():
        return values
    m = values[ok].mean()
    return values / m if m > 0 else values
