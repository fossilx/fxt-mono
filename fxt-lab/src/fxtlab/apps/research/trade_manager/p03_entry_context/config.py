#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p03_entry_context: config + the pre-registered hypotheses

    cfg = EntryContextConfig(baseline="7ae4f1c9538f")     # a p01 result (its folder name)
    cfg.hash

The hypotheses are fixed here, before any p03 result exists. Each compares net R
per trade (under `policy`) between two groups of proposals:

    H1  daily trend:  with the trade (+1)  vs  against it (-1)
    H2  4-hour trend: with vs against
    H3  hourly trend: with vs against
    H4  room to the nearest zone ahead: top third  vs  bottom third
    H5  zone behind the trade: strong (>= 2 swings)  vs  weak or none (<= 1)

H1 comes partly from looking at p01 (the entry edge appeared in each pair's
long-run direction), so it's a development hypothesis on those six pairs and
only counts as evidence on pairs that weren't looked at (README: confirmation run).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from fxtlake.core.hashing import content_hash
from fxtlab.manager.features import ContextConfig

from ..common.tools import GBMParams

__all__ = ["EntryContextConfig", "HYPOTHESES", "Hypothesis", "FEATURE_SETS", "CONFIG_TYPE"]

CONFIG_TYPE = "trade_manager/p03_entry_context@1"

#: the filter is run once per feature set
FEATURE_SETS: tuple[str, ...] = ("entry", "entry+context")


class Hypothesis(BaseModel):
    model_config = ConfigDict(frozen=True)
    key: str
    text: str
    feature: str
    #: "eq": A = feature == a, B = feature == b; "tercile": A = top third, B = bottom third;
    #: "ge": A = feature >= a, B = feature <= b
    rule: Literal["eq", "tercile", "ge"]
    a: float = 0.0
    b: float = 0.0


HYPOTHESES: tuple[Hypothesis, ...] = (
    Hypothesis(key="H1", text="daily trend with vs against", feature="trend_1d", rule="eq", a=1, b=-1),
    Hypothesis(key="H2", text="4-hour trend with vs against", feature="trend_4h", rule="eq", a=1, b=-1),
    Hypothesis(key="H3", text="hourly trend with vs against", feature="trend_1h", rule="eq", a=1, b=-1),
    Hypothesis(key="H4", text="room to the zone ahead: top vs bottom third", feature="room_atr", rule="tercile"),
    Hypothesis(key="H5", text="zone behind: strong (>=2) vs weak (<=1)", feature="back_strength", rule="ge", a=2, b=1),
)


class EntryContextConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    #: p01 result (folder name under p01's results/)
    baseline: str
    #: the frozen management policy (a p01 policy name)
    policy: str = "breakeven_trail[1R,mid]"
    context: ContextConfig = ContextConfig()
    kinds: tuple[Literal["real", "random"], ...] = ("real", "random")
    model: Literal["gbm", "ridge"] = "gbm"
    gbm: GBMParams = GBMParams()
    ridge_alpha: float = Field(10.0, gt=0)
    #: the filter declines proposals predicted below this
    margin_r: float = 0.0
    first_test_year: int | None = None
    min_train_years: int = Field(3, ge=1)

    @property
    def hash(self) -> str:
        return content_hash(CONFIG_TYPE, self.model_dump(mode="json"))

    def label(self) -> str:
        return f"entry context on p01 {self.baseline} under {self.policy} ({self.model})"
