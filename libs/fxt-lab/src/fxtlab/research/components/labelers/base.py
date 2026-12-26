#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.labelers.base`

What every labeler shares: the `labels` table contract and the base config.

    labels (core columns, in order; extras follow)
        event_id     str            from the events
        symbol       str                                                      builder
        strategy_id  str            sampler label + "_" + side rule, e.g. cusum_h3_follow   builder
        t0           datetime       the event's decision time
        side         i8             +1 long / -1 short (side rule applied to direction)
        t1           datetime?      exit time: end of the label's life [t0, t1)
        ret          f64?           side-adjusted log return at t1 (mid, gross)
        target       (by kind)?     what models learn; dtype from `target_kind()`
        status       str            "ok" / "insufficient_data"
        reason       str?           why insufficient; null when ok

`t1` is what makes labelers swappable: purging, the embargo and uniqueness
weights only need each label's life. A labeler with no natural exit still sets
t1 to the end of its horizon.

Every year the events have a file for gets a labels file, even with no events.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Any, Literal

import polars as pl
from pydantic import Field, field_validator

from fxtlab.research.core import (
    BuildContext,
    Column,
    ComponentConfig,
    ComponentError,
    Inputs,
    TableContract,
)
from fxtlab.research.components.side_rules import SideRuleConfig, side_rule, side_rule_names

__all__ = ["LABELS", "STATUSES", "LabelerConfig", "TargetKind"]

TargetKind = Literal["binary", "multiclass", "regression"]
STATUSES = ("ok", "insufficient_data")
_TARGET_DTYPES: dict[str, pl.DataType] = {"binary": pl.Int8(), "multiclass": pl.Int8(),
                                         "regression": pl.Float64()}


#!================================================================================(80)
#! contract
#!--------------------------------------------------------------------------------(80)
def _target_null_iff_insufficient(df: pl.DataFrame) -> bool | str:
    bad = df.filter(pl.col("target").is_null() != (pl.col("status") != "ok")).height
    return "" if bad == 0 else f"{bad} rows where target is null but status is ok (or the reverse)"


def _t1_after_t0(df: pl.DataFrame) -> bool | str:
    ok = df.filter(pl.col("status") == "ok")
    bad = ok.filter(pl.col("t1").is_null() | (pl.col("t1") <= pl.col("t0"))).height
    return "" if bad == 0 else f"{bad} ok rows without t1 > t0"


def _reason_iff_insufficient(df: pl.DataFrame) -> bool | str:
    bad = df.filter(pl.col("reason").is_null() != (pl.col("status") == "ok")).height
    return "" if bad == 0 else f"{bad} rows where reason doesn't match status"


LABELS = TableContract(
    name="labels",
    columns=(
        Column("event_id", pl.String),
        Column("symbol", pl.String),
        Column("strategy_id", pl.String, description="sampler label + side rule"),
        Column("t0", pl.Datetime, description="the event's decision time"),
        Column("side", pl.Int8, description="+1 long / -1 short"),
        Column("t1", pl.Datetime, nullable=True, description="exit time; end of the label's life"),
        Column("ret", pl.Float64, nullable=True, description="side-adjusted log return at t1"),
        Column("target", None, nullable=True, description="what models learn (dtype by target kind)"),
        Column("status", pl.String, description="ok / insufficient_data"),
        Column("reason", pl.String, nullable=True, description="why insufficient"),
    ),
    builder_columns=("symbol", "strategy_id"),
    key=("event_id",),
    sort=("t0",),
    time_column="t0",
    checks=(
        ("side is +1/-1", lambda df: df["side"].is_in([1, -1]).all()),
        ("status known", lambda df: df["status"].is_in(list(STATUSES)).all()),
        ("target null exactly when insufficient", _target_null_iff_insufficient),
        ("ok labels have t1 > t0", _t1_after_t0),
        ("reason exactly when insufficient", _reason_iff_insufficient),
    ),
)


#!================================================================================(80)
#! base config
#!--------------------------------------------------------------------------------(80)
class LabelerConfig(ComponentConfig):
    """ Unregistered base for labelers. """
    contract = LABELS

    side_rule: str = Field("follow", description="side rule applied to the sampler's direction")

    @field_validator("side_rule")
    @classmethod
    def _known_side_rule(cls, v: str) -> str:
        if v not in side_rule_names():
            raise ValueError(f"unknown side rule {v!r}; known: {', '.join(side_rule_names())}")
        return v

    def rule(self) -> SideRuleConfig:
        return side_rule(self.side_rule)

    def target_kind(self) -> TargetKind:
        raise NotImplementedError

    def classes(self) -> tuple[str, ...]:
        """ Class names in index order, for multiclass targets. """
        return ()

    @classmethod
    def catalog_extras(cls) -> dict[str, Any]:
        try:
            cfg = cls()
            return {"target_kind": cfg.target_kind(), "classes": list(cfg.classes())}
        except Exception:
            return {}

    #! ---- builder hooks ----------------------------------------------------------
    def finalize(self, df: pl.DataFrame, ctx: BuildContext) -> pl.DataFrame:
        expected = _TARGET_DTYPES[self.target_kind()]
        if df.schema["target"] != expected:
            raise ComponentError(f"{self.typeid()}: target is {df.schema['target']}, "
                                 f"a {self.target_kind()} target must be {expected}")
        #! a preview fed a plain events frame has no sampler config: label it "events"
        sampler = ctx.upstream_config("events").label() if "events" in ctx.upstream else "events"
        strategy = f"{sampler}_{self.side_rule}"
        return df.with_columns(pl.lit(ctx.symbol, dtype=pl.String).alias("symbol"),
                               pl.lit(strategy, dtype=pl.String).alias("strategy_id"))

    def partition_years(self, inputs: Inputs) -> set[int]:
        return set(inputs.upstream_years.get("events", ()))


    
