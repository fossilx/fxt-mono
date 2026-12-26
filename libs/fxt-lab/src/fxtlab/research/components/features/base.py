#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.features.base`

Feature groups (feature library spec §3–§5, component contract spec §6.1).

A feature group is one registered config + one function that computes several
named features from the same inputs. Each feature has a `FeatureSpec` (name,
dtype, signed, levels, description); names carry their parameters
(`ret_24b`, `vol_ratio_24b_120b`), so different settings give different names.

Join kinds (spec §4): only `bar` is built. A bar feature is keyed by
`(symbol, bar_time)`, where `bar_time` is the bar's close (when the value
becomes known), and reaches an event through a backward as-of join at `t0`
(`matrix.features_at`).

Implementations return a **wide** frame: `bar_time` + one column per feature
name, nothing else. The base turns it into the stored **long** table:

    symbol      str                                          builder
    bar_time    datetime (UTC)   the bar's close
    name        str              a name from the group's specs
    value       f64?             float / int / bool features (bool as 0/1)
    value_str   str?             category features (one of the spec's levels)

**Missing means absent**: warmup bars, nulls and non-finite values have no row,
so "not computable at this bar" looks the same for every feature.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import timedelta
from typing import Any, ClassVar, Literal

import polars as pl
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from fxtlake.derived.bars import INTERVALS
from fxtlake.schemas import BAR_TIME
from fxtlab.research.components.samplers.base import close_times
from fxtlab.research.core import (
    Bars,
    BuildContext,
    Column,
    ComponentConfig,
    ComponentError,
    InputDecl,
    Inputs,
    TableContract,
)

__all__ = ["BAR_FEATURES", "FeatureDType", "FeatureGroupConfig", "FeatureSpec", "JoinKind"]

JoinKind = Literal["bar", "event", "static", "interval", "release"]
FeatureDType = Literal["float", "int", "bool", "category"]


#!================================================================================(80)
#! specs
#!--------------------------------------------------------------------------------(80)
class FeatureSpec(BaseModel):
    """ The description of one named feature. """
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    dtype: FeatureDType = "float"
    signed: bool = Field(False, description="its sign says which way price went (aligned with side later)")
    levels: tuple[str, ...] = ()          # categories only, fixed order
    description: str = ""

    @field_validator("name")
    @classmethod
    def _safe_name(cls, v: str) -> str:
        if not v or not v[0].isalpha() or not v.replace("_", "").isalnum() or v != v.lower():
            raise ValueError(f"feature name {v!r}: lowercase letters, digits, '_', starting with a letter")
        return v

    @model_validator(mode="after")
    def _levels(self) -> FeatureSpec:
        if (self.dtype == "category") != bool(self.levels):
            raise ValueError(f"{self.name}: levels are required for (and only for) category features")
        if self.signed and self.dtype not in ("float", "int"):
            raise ValueError(f"{self.name}: only numeric features can be signed")
        return self

    @property
    def polars_dtype(self) -> pl.DataType:
        return {"float": pl.Float64(), "int": pl.Int64(), "bool": pl.Boolean(),
                "category": pl.Enum(list(self.levels))}[self.dtype]


#!================================================================================(80)
#! contract (join kind: bar)
#!--------------------------------------------------------------------------------(80)
def _one_value(df: pl.DataFrame) -> bool | str:
    bad = df.filter(pl.col("value").is_null() == pl.col("value_str").is_null()).height
    return "" if bad == 0 else f"{bad} rows without exactly one of value / value_str"


def _finite(df: pl.DataFrame) -> bool | str:
    v = df["value"].drop_nulls()
    bad = v.len() - v.filter(v.is_finite()).len()
    return "" if bad == 0 else f"{bad} non-finite values"


BAR_FEATURES = TableContract(
    name="features[bar]",
    columns=(
        Column("symbol", pl.String),
        Column("bar_time", pl.Datetime, description="the bar's close: when the value becomes known"),
        Column("name", pl.String),
        Column("value", pl.Float64, nullable=True),
        Column("value_str", pl.String, nullable=True),
    ),
    builder_columns=("symbol",),
    key=("bar_time", "name"),
    sort=("bar_time", "name"),
    time_column="bar_time",
    checks=(("exactly one of value / value_str", _one_value), ("values finite", _finite)),
)


#!================================================================================(80)
#! base config
#!--------------------------------------------------------------------------------(80)
class FeatureGroupConfig(ComponentConfig):
    """ Unregistered base for bar feature groups. """
    contract = BAR_FEATURES
    join: ClassVar[JoinKind] = "bar"

    interval: str = Field("1HOUR", description="bar interval the features are computed on")

    @field_validator("interval")
    @classmethod
    def _known_interval(cls, v: str) -> str:
        if v not in INTERVALS:
            raise ValueError(f"unknown bar interval {v!r}; known: {', '.join(INTERVALS)}")
        return v

    @property
    def bar_width(self) -> timedelta:
        return timedelta(seconds=INTERVALS[self.interval].seconds)

    #! ---- what the group produces -------------------------------------------------
    def specs(self) -> tuple[FeatureSpec, ...]:
        raise NotImplementedError

    def names(self) -> tuple[str, ...]:
        return tuple(s.name for s in self.specs())

    def signed_names(self) -> tuple[str, ...]:
        return tuple(s.name for s in self.specs() if s.signed)

    def spec_map(self) -> dict[str, FeatureSpec]:
        specs = self.specs()
        out = {s.name: s for s in specs}
        if len(out) != len(specs):
            raise ComponentError(f"{self.typeid()}: duplicate feature names")
        return out

    @classmethod
    def catalog_extras(cls) -> dict[str, Any]:
        try:
            return {"join": cls.join, "specs": [s.model_dump() for s in cls().specs()]}
        except Exception:
            return {"join": cls.join}

    #! ---- inputs -----------------------------------------------------------------
    def bar_columns(self) -> tuple[str, ...]:
        return (BAR_TIME, "mid_close")

    def requires(self) -> tuple[InputDecl, ...]:
        return (Bars(self.interval, self.bar_columns()),)

    def bars(self, inputs: Inputs) -> pl.DataFrame:
        """ This group's bars, sorted, with `bar_time` = close time. """
        return close_times(inputs.bars(self.interval), self.bar_width).rename({"t": "bar_time"})

    def partition_years(self, inputs: Inputs) -> set[int]:
        return set(self.bars(inputs)["bar_time"].dt.year().unique().to_list())

    #! ---- wide -> long -------------------------------------------------------------
    def finalize(self, df: pl.DataFrame, ctx: BuildContext) -> pl.DataFrame:
        specs = self.spec_map()
        cols = [c for c in df.columns if c != "bar_time"]
        if "bar_time" not in df.columns or set(cols) != set(specs):
            missing, extra = sorted(set(specs) - set(cols)), sorted(set(cols) - set(specs))
            raise ComponentError(f"{self.typeid()}: implementation must return bar_time + exactly its "
                                 f"feature names (missing {missing}, unexpected {extra})")
        parts = []
        for name, spec in specs.items():
            col = pl.col(name)
            if spec.dtype == "category":
                bad = df.filter(col.is_not_null() & ~col.cast(pl.String).is_in(list(spec.levels))).height
                if bad:
                    raise ComponentError(f"{self.typeid()}: {name} has {bad} values outside its levels")
                part = df.select("bar_time", pl.lit(name).alias("name"),
                                 pl.lit(None, dtype=pl.Float64).alias("value"),
                                 col.cast(pl.String).alias("value_str"))
                part = part.filter(pl.col("value_str").is_not_null())
            else:
                part = df.select("bar_time", pl.lit(name).alias("name"),
                                 col.cast(pl.Float64).alias("value"),
                                 pl.lit(None, dtype=pl.String).alias("value_str"))
                part = part.filter(pl.col("value").is_not_null() & pl.col("value").is_finite())
            parts.append(part)
        long = pl.concat(parts, how="vertical") if parts else pl.DataFrame()
        return (long.with_columns(pl.lit(ctx.symbol, dtype=pl.String).alias("symbol"))
                .sort("bar_time", "name"))


