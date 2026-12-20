#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.policies`: rule policies

Fixed management rules run through the same broker as a trained agent will.
They check the simulator, and they're the bar an agent has to beat out of sample.
All accept every proposal; deciding *whether* to trade is the agent's job.

    policy                 what it does
    fixed(tp=2, max=None)  initial stop + take-profit at `tp_r` R (None = the proposal's TP), close after max_bars
    trail_only(mid)        trailing stop from the first decision, no take-profit
    breakeven_trail        stop to breakeven at +be_at_r R (MFE), then trail
    partial_trail          close half at +partial_at_r R (MFE), stop to breakeven, trail the rest
    time_decay             trail that tightens as the trade ages (wide -> mid -> tight)

Triggers like "+1R" are checked at decision times against the MFE so far, so a rule
reacts at the next decision after the level was reached (the same granularity an
agent has). Each policy is a hashed config; `.name` is its short label.

    default_policies()   -> the baseline set used by the p01 project
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from fxtlake.core.hashing import content_hash

from .broker import TRAIL_NAMES, Action, EntryDecision, ProposalView, TradeState

__all__ = [
    "RulePolicy", "Fixed", "TrailOnly", "BreakevenTrail", "PartialTrail", "TimeDecay", "POLICIES",
    "default_policies",
]

TrailName = Literal["tight", "mid", "wide"]
_TRAIL_ACTION = {"tight": Action.TRAIL_TIGHT, "mid": Action.TRAIL_MID, "wide": Action.TRAIL_WIDE}


def _trail_to(state: TradeState, trail: TrailName) -> Action:
    return Action.HOLD if state.trail == TRAIL_NAMES.index(trail) else _TRAIL_ACTION[trail]


class RulePolicy(BaseModel):
    """ Base: a hashed, frozen config with entry() and step(). """
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: ClassVar[str] = "rule"

    @property
    def hash(self) -> str:
        return content_hash(f"manager/{type(self).__name__}@1", self.model_dump(mode="json"))

    @property
    def name(self) -> str:
        return self.kind

    def entry(self, view: ProposalView) -> EntryDecision:
        return EntryDecision(1.0, None)

    def step(self, state: TradeState) -> Action:
        return Action.HOLD


#!================================================================================(80)
#! policies
#!--------------------------------------------------------------------------------(80)
class Fixed(RulePolicy):
    """ Initial stop + a fixed take-profit; optional time exit. tp_r=None uses the proposal's TP
        (none if it has none). With tp_r=1 and max_bars=48 it's the v3 triple barrier (k=1R). """
    kind: ClassVar[str] = "fixed"
    tp_r: float | None = Field(2.0, gt=0)
    max_bars: int | None = Field(None, ge=1)

    @property
    def name(self) -> str:
        tp = "prop" if self.tp_r is None else f"{self.tp_r:g}R"
        return f"fixed[{tp}" + (f",{self.max_bars}b]" if self.max_bars else "]")

    def entry(self, view: ProposalView) -> EntryDecision:
        return EntryDecision(1.0, "proposal" if self.tp_r is None else self.tp_r)

    def step(self, state: TradeState) -> Action:
        if self.max_bars is not None and state.bars_held >= self.max_bars:
            return Action.CLOSE
        return Action.HOLD


class TrailOnly(RulePolicy):
    """ Trailing stop from the first decision (right after the fill); no take-profit. """
    kind: ClassVar[str] = "trail_only"
    trail: TrailName = "mid"

    @property
    def name(self) -> str:
        return f"trail_only[{self.trail}]"

    def step(self, state: TradeState) -> Action:
        return _trail_to(state, self.trail)


class BreakevenTrail(RulePolicy):
    """ Initial stop until MFE reaches be_at_r; then stop to breakeven, then trail. """
    kind: ClassVar[str] = "breakeven_trail"
    be_at_r: float = Field(1.0, gt=0)
    trail: TrailName = "mid"

    @property
    def name(self) -> str:
        return f"breakeven_trail[{self.be_at_r:g}R,{self.trail}]"

    def step(self, state: TradeState) -> Action:
        if state.mfe_r < self.be_at_r:
            return Action.HOLD
        if state.stop_r < 0 and state.unrealized_r > 0:
            return Action.STOP_BREAKEVEN
        return _trail_to(state, self.trail)


class PartialTrail(RulePolicy):
    """ At MFE >= partial_at_r: close half, then stop to breakeven, then trail the rest. """
    kind: ClassVar[str] = "partial_trail"
    partial_at_r: float = Field(1.0, gt=0)
    trail: TrailName = "mid"

    @property
    def name(self) -> str:
        return f"partial_trail[{self.partial_at_r:g}R,{self.trail}]"

    def step(self, state: TradeState) -> Action:
        if state.mfe_r < self.partial_at_r:
            return Action.HOLD
        if state.fraction_open > 0.75:
            return Action.CLOSE_HALF
        if state.stop_r < 0 and state.unrealized_r > 0:
            return Action.STOP_BREAKEVEN
        return _trail_to(state, self.trail)


class TimeDecay(RulePolicy):
    """ Trail from the start, tightening with age: `stages` = ((from_bar, trail), ...). """
    kind: ClassVar[str] = "time_decay"
    stages: tuple[tuple[int, TrailName], ...] = ((0, "wide"), (24, "mid"), (48, "tight"))

    @model_validator(mode="after")
    def _check(self) -> TimeDecay:
        bars = [b for b, _ in self.stages]
        if not bars or bars[0] != 0 or bars != sorted(set(bars)):
            raise ValueError("stages must start at bar 0 and increase")
        return self

    @property
    def name(self) -> str:
        return "time_decay[" + ",".join(f"{b}:{t}" for b, t in self.stages) + "]"

    def step(self, state: TradeState) -> Action:
        trail = [t for b, t in self.stages if state.bars_held >= b][-1]
        return _trail_to(state, trail)


POLICIES: dict[str, type[RulePolicy]] = {
    c.kind: c for c in (Fixed, TrailOnly, BreakevenTrail, PartialTrail, TimeDecay)
}


def default_policies() -> list[RulePolicy]:
    """ The baseline set: the plain fixed target, the v3 barrier, and the trailing family. """
    return [
        Fixed(tp_r=2.0),
        Fixed(tp_r=1.0, max_bars=48),
        TrailOnly(trail="mid"),
        TrailOnly(trail="wide"),
        BreakevenTrail(),
        PartialTrail(),
        TimeDecay(),
    ]
