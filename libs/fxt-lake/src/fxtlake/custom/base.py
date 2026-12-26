#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlake.custom.base

SeriesDef: everything a custom series declares. The build, the checks, the metadata
and the CLI work from this, so a new method only implements:

    TRANSFORM      (name, version) of the method; bump the version on a bug fix
    COLUMNS        output columns after `time`: name -> (dtype, how 1MIN rows combine into a bar)
    input_symbols  which symbols' 1MIN bars (lake/derived) it reads
    out_symbols    the symbols it produces
    compute        one year of input closes -> one 1MIN frame per output symbol
    method_checks  (optional) checks specific to the method

Every series is computed at 1MIN; coarser intervals are resampled from the series' own
1MIN files, so a 1HOUR bar always agrees with the minutes inside it.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any, ClassVar, Literal

import polars as pl
from pydantic import BaseModel, ConfigDict, Field, field_validator

from fxtlake.core.checks import Check
from fxtlake.core.hashing import content_hash
from fxtlake.derived.bars import get_interval
from fxtlake.schemas import BAR_TIME

__all__ = ["BASE_INTERVAL", "Agg", "SeriesDef", "resample_series"]

BASE_INTERVAL = "1MIN"
Agg = Literal["first", "last", "min", "max", "sum"]

#: fields that don't change any stored number, so they aren't part of the definition
NOT_HASHED = {"description", "first_year", "intervals"}


#!================================================================================(80)
#! main
#!--------------------------------------------------------------------------------(80)
class SeriesDef(BaseModel, ABC):
    """ One custom series. Frozen: the same name always means the same numbers. """
    model_config = ConfigDict(frozen=True, extra="forbid")

    TRANSFORM: ClassVar[tuple[str, int]]
    COLUMNS: ClassVar[dict[str, tuple[Any, Agg]]]

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")       # the `series=` folder
    description: str = ""
    market: str = "forex"                                 # market of the input symbols
    intervals: tuple[str, ...] = (BASE_INTERVAL, "1HOUR")
    first_year: int = 2013                                # first year lake-check expects

    @field_validator("intervals")
    @classmethod
    def _intervals(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if not v or v[0] != BASE_INTERVAL or len(set(v)) != len(v):
            raise ValueError(f"intervals must be distinct and start with {BASE_INTERVAL}, got {v}")
        for name in v:
            get_interval(name)                            # ValueError if unknown
        return v

    #! ---- what a method implements ---------------------------------------------
    @property
    @abstractmethod
    def input_symbols(self) -> tuple[str, ...]: ...

    @property
    @abstractmethod
    def out_symbols(self) -> tuple[str, ...]: ...

    @abstractmethod
    def compute(self, closes: pl.DataFrame) -> dict[str, pl.DataFrame]:
        """ `closes`: `time` + one 1MIN mid_close column per input symbol, on the union of
            their bar times (null = that symbol has no bar). Columns may be missing only in a
            forced build. Returns {out symbol: time + COLUMNS}, rows with no value left out.
            Must be causal: a row may only use rows at or before its own time.
        """

    def method_checks(self, frames: Mapping[str, pl.DataFrame], closes: pl.DataFrame) -> list[Check]:
        """ Extra checks on the 1MIN frames (each Check is called with None). """
        return []

    #! ---- identity -------------------------------------------------------------
    def definition(self) -> dict[str, Any]:
        """ Everything the stored numbers depend on, except the method's version. """
        return self.model_dump(mode="json", exclude=NOT_HASHED)

    @property
    def definition_hash(self) -> str:
        return content_hash(f"series/{self.TRANSFORM[0]}", self.definition())

    @classmethod
    def schema(cls) -> pl.Schema:
        return pl.Schema({BAR_TIME: pl.Datetime("us", "UTC"), **{c: t for c, (t, _a) in cls.COLUMNS.items()}})


def resample_series(df: pl.DataFrame, defn: SeriesDef, interval: str) -> pl.DataFrame:
    """ 1MIN rows -> bars of `interval` (open time, left-closed, sparse: as fxtlake.derived.bars). """
    return (
        df.sort(BAR_TIME)
        .group_by_dynamic(BAR_TIME, every=get_interval(interval).every, closed="left", label="left")
        .agg(getattr(pl.col(c), how)() for c, (_t, how) in defn.COLUMNS.items())
        .cast(dict(defn.schema()))
        .select(list(defn.schema()))
    )
#-
