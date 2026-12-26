#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.samplers.base`

What every sampler shares: the `events` table contract, the base config, and
two helpers for implementations.

    events (core columns, in order; extras follow)
        event_id   str     sha256("<config hash>|<symbol>|<t0 iso>")[:16]   builder
        symbol     str                                                       builder
        t0         datetime (UTC)  decision time = close of the firing bar; unique, sorted
        direction  i8      +1 / -1, which way the sampler fired (not a trade side)
        price_t0   f64     the sampler's price at t0 (the firing bar's close)

Implementations return `t0`, `direction`, `price_t0` (+ any extras). Point in
time is their job: a fire at t0 may only use bars that closed at or before t0.

Every year that has bars (by bar close time) gets a file, even with no events.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import hashlib
from datetime import timedelta

import polars as pl
from pydantic import Field, field_validator

from fxtlake.derived.bars import INTERVALS
from fxtlake.schemas import BAR_TIME
from fxtlab.research.core import (
    Bars,
    BuildContext,
    Column,
    ComponentConfig,
    InputDecl,
    Inputs,
    TableContract,
)

__all__ = ["EVENTS", "SamplerConfig", "close_times", "events_from_fires"]


#!================================================================================(80)
#! contract
#!--------------------------------------------------------------------------------(80)
def _finite_positive_price(df: pl.DataFrame) -> bool | str:
    p = df["price_t0"]
    bad = df.height - p.filter(p.is_finite() & (p > 0)).len()
    return "" if bad == 0 else f"{bad} rows with a non-finite or non-positive price_t0"


EVENTS = TableContract(
    name="events",
    columns=(
        Column("event_id", pl.String, description="stable id: config hash + symbol + t0"),
        Column("symbol", pl.String),
        Column("t0", pl.Datetime, description="decision time: close of the firing bar (UTC)"),
        Column("direction", pl.Int8, description="+1 / -1: which way the sampler fired"),
        Column("price_t0", pl.Float64, description="the sampler's price at t0"),
    ),
    builder_columns=("event_id", "symbol"),
    key=("t0",),
    sort=("t0",),
    time_column="t0",
    checks=(
        ("direction is +1/-1", lambda df: df["direction"].is_in([1, -1]).all()),
        ("price_t0 finite and positive", _finite_positive_price),
        ("event_id unique", lambda df: df["event_id"].n_unique() == df.height),
    ),
)


#!================================================================================(80)
#! base config
#!--------------------------------------------------------------------------------(80)
class SamplerConfig(ComponentConfig):
    """ Unregistered base for samplers. """
    contract = EVENTS

    interval: str = Field("1HOUR", description="bar interval the sampler walks")
    price: str = Field("mid_close", description="bar column used as the price")

    @field_validator("interval")
    @classmethod
    def _known_interval(cls, v: str) -> str:
        if v not in INTERVALS:
            raise ValueError(f"unknown bar interval {v!r}; known: {', '.join(INTERVALS)}")
        return v

    @property
    def bar_width(self) -> timedelta:
        return timedelta(seconds=INTERVALS[self.interval].seconds)

    def label(self) -> str:
        """ Short id used in strategy ids and plot titles, e.g. 'cusum_h3'. """
        return self.name

    def bar_columns(self) -> tuple[str, ...]:
        return (BAR_TIME, self.price)

    def requires(self) -> tuple[InputDecl, ...]:
        return (Bars(self.interval, self.bar_columns()),)

    def bars(self, inputs: Inputs) -> pl.DataFrame:
        """ This sampler's bars with `t` = close time, sorted (see `close_times`). """
        return close_times(inputs.bars(self.interval), self.bar_width)

    #! ---- builder hooks ----------------------------------------------------------
    def finalize(self, df: pl.DataFrame, ctx: BuildContext) -> pl.DataFrame:
        prefix = f"{ctx.config_hash}|{ctx.symbol}|"
        ids = [hashlib.sha256(f"{prefix}{t.isoformat()}".encode()).hexdigest()[:16] for t in df["t0"]]
        return df.with_columns(pl.Series("event_id", ids, dtype=pl.String),
                               pl.lit(ctx.symbol, dtype=pl.String).alias("symbol"))

    def partition_years(self, inputs: Inputs) -> set[int]:
        """ Every year with a bar close gets an events file, even with no events. """
        t = self.bars(inputs)["t"]
        return set(t.dt.year().unique().to_list())


#!================================================================================(80)
#! helpers for implementations
#!--------------------------------------------------------------------------------(80)
def close_times(bars: pl.DataFrame, width: timedelta, time_col: str = BAR_TIME) -> pl.DataFrame:
    """ Add `t` = bar close time (bars are stamped with their open time); sort by it. """
    return bars.with_columns((pl.col(time_col) + width).alias("t")).sort("t")


def events_from_fires(fired: pl.DataFrame, bars: pl.DataFrame, price: str) -> pl.DataFrame:
    """ Fires (`t`, `direction`, extras...) -> events core columns + extras.

        `bars` must have the close-time column `t` (see `close_times`); the
        event's price is that bar's `price` column.
    """
    extras = [c for c in fired.columns if c not in ("t", "direction")]
    return (
        fired.join(bars.select("t", pl.col(price).alias("price_t0")), on="t", how="left")
        .sort("t")
        .select(pl.col("t").alias("t0"), pl.col("direction").cast(pl.Int8), "price_t0", *extras)
    )


