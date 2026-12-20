#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p05_wicktator: config

    cfg = WickConfig(export_hash="c7f86cdeb016")           # the defaults are the pre-registered run
    cfg = cfg.model_copy(update={"trigger": "post"})       # a secondary variant
    cfg.hash                                               -> results folder name

Test 1 (direction)
    horizons_hours   signed move from the first hourly close after the call to the first close
                     at least this many calendar hours later (24 = a day, 120 = a trading week)
    vol_days         the move is also scaled by the trailing hourly volatility (vol_days x 24 bars)
                     x sqrt(bars), so calls on different pairs / indices pool
    index            how the currency indices are built (manual.common.strength): least squares
                     on the 28 pairs, each currency against the other seven
    permutations     the control: the same calls with sides shuffled within each pair / currency

Test 2 (trades)
    trigger          "break": wait up to window_hours after the post for an hourly close beyond the
                     extreme of the previous break_bars bars in the setup's direction (a proxy
                     for his "break of the correction"); "post": enter at the post
    swing_bars       initial stop at the swing extreme of the last swing_bars hourly bars
                     (his "below structure"); the broker's floors still apply
    policies         management, frozen: breakeven-then-trail (primary) and a 3R target
    random_seeds     controls: the same setups and trigger with a random side, one draw per seed

`export_hash` ties a result to the export it came from (export.json, written by
`import`); it's part of the hash. `data="synthetic"` swaps the lake for random walks
(plumbing only, a separate hash).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fxtlake.core.hashing import content_hash
from fxtlab.manager.broker import BrokerConfig
from fxtlab.manager.policies import POLICIES, RulePolicy
from fxtlab.apps.research.manual.common.strength import StrengthConfig

__all__ = ["WickConfig", "CONFIG_TYPE", "DEFAULT_BROKER"]

CONFIG_TYPE = "manual/p05_wicktator@1"

#: he holds big moves over the weekend; a week of hourly decisions plus slack
DEFAULT_BROKER = BrokerConfig(flat_on_weekend=False, max_hold_bars=600)


class WickConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    #!-- data
    data: Literal["lake", "synthetic"] = "lake"
    synthetic_seed: int = Field(0, ge=0)
    export_hash: str = ""
    tz_offset_hours: int = Field(0, ge=-12, le=14)
    source_name: str = "dukascopy"
    market: str = "forex"

    #!-- test 1: direction
    horizons_hours: tuple[int, ...] = (24, 120)
    vol_days: int = Field(20, ge=2)
    index: StrengthConfig = StrengthConfig()
    permutations: int = Field(2000, ge=0)

    #!-- test 2: trades
    trigger: Literal["break", "post"] = "break"
    break_bars: int = Field(5, ge=1)
    window_hours: int = Field(72, ge=1)
    swing_bars: int = Field(24, ge=2)
    broker: BrokerConfig = DEFAULT_BROKER
    policies: tuple[dict[str, Any], ...] = ({"kind": "breakeven_trail"}, {"kind": "fixed", "tp_r": 3.0})
    random_seeds: int = Field(49, ge=0)

    @field_validator("horizons_hours")
    @classmethod
    def _horizons(cls, v: tuple[int, ...]) -> tuple[int, ...]:
        if not v or min(v) < 1:
            raise ValueError("need horizons >= 1 hour")
        return tuple(sorted(set(v)))

    @field_validator("policies")
    @classmethod
    def _policies(cls, v: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
        for d in v:
            if d.get("kind") not in POLICIES:
                raise ValueError(f"unknown policy kind {d.get('kind')!r} (known: {sorted(POLICIES)})")
        return v

    def policy_objects(self) -> list[RulePolicy]:
        return [POLICIES[d["kind"]](**{k: x for k, x in d.items() if k != "kind"}) for d in self.policies]

    @property
    def primary_policy(self) -> str:
        return self.policy_objects()[0].name

    @property
    def hash(self) -> str:
        return content_hash(CONFIG_TYPE, self.model_dump(mode="json"))

    def label(self) -> str:
        data = "" if self.data == "lake" else f", SYNTHETIC seed {self.synthetic_seed}"
        tz = "" if not self.tz_offset_hours else f", times {self.tz_offset_hours:+d}h"
        trig = (f"break of {self.break_bars}-bar extreme within {self.window_hours}h" if self.trigger == "break"
                else "entry at the post")
        return f"wicktator calls, export {self.export_hash or '?'} ({trig}{tz}{data})"
