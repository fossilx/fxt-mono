#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p01_rule_baselines: config

    cfg = BaselineConfig(symbols=("EURJPY", "USDJPY"))
    cfg = cfg.model_copy(update={"source": DonchianConfig(channel=55)})
    cfg.policy_objects()   -> [Fixed(...), TrailOnly(...), ...]   (default_policies() when `policies` is empty)
    cfg.hash               -> results folder name

`source` is any bar source (`fxtlab.manager.sources.BarSource`: Donchian, MA cross,
RSI reversion), chosen by its `kind`. Configs saved before sources had a kind load
as Donchian, and before the broker had `min_stop_bp` as no floor (what produced them).

`exclude` drops proposals (real and random) inside (symbol, start, end) windows,
start inclusive, end exclusive, ISO dates UTC. The default removes EURCHF under the
SNB's 1.20 floor: ATR there is near zero, so R-multiples are meaningless.

`data` is part of the hash, so a synthetic run never lands in (or overwrites)
the folder of a real one. `sides` restricts the study to longs or shorts: the
random control is then one-sided too, at the same rate, so a pair's drift shows
up in the control as well.

Policies are given as dicts ({"kind": "trail_only", "trail": "wide"}) so the
config stays one plain hashable document; `kind` is a key of fxtlab.manager.policies.POLICIES.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

import polars as pl

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from fxtlake.core.hashing import content_hash
from fxtlab.manager.broker import BrokerConfig
from fxtlab.manager.policies import POLICIES, RulePolicy, default_policies
from fxtlab.manager.sources import BarSource, DonchianConfig

from ..common import LOCKBOX_YEAR

__all__ = ["BaselineConfig", "CONFIG_TYPE"]

CONFIG_TYPE = "trade_manager/p01_rule_baselines@1"


class BaselineConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    #!-- data
    #: "lake" = real bars; "synthetic" = a random walk per symbol (fxtlab.manager.testing), seeded by synthetic_seed
    data: Literal["lake", "synthetic"] = "lake"
    synthetic_seed: int = Field(0, ge=0)
    synthetic_years: tuple[int, int] = (2016, 2021)   # 6 years: enough for p02 walk-forward folds
    symbols: tuple[str, ...] = ("EURJPY",)
    exclude: tuple[tuple[str, str, str], ...] = (("EURCHF", "2011-09-06", "2015-02-01"),)
    #: () = every year with 1MIN bars, minus exclude_years
    years: tuple[int, ...] = ()
    exclude_years: tuple[int, ...] = (LOCKBOX_YEAR,)
    source_name: str = "dukascopy"
    market: str = "forex"

    #!-- what runs
    source: BarSource = DonchianConfig()
    broker: BrokerConfig = BrokerConfig()
    #: "long" / "short" = only proposals on that side (real and random)
    sides: Literal["both", "long", "short"] = "both"
    #: () = default_policies()
    policies: tuple[dict[str, Any], ...] = ()
    #: random-proposal controls per symbol, each at the source's rate
    random_seeds: int = Field(3, ge=0)
    #: keep every decision step (large); episode replays re-simulate instead
    keep_steps: bool = False

    @model_validator(mode="before")
    @classmethod
    def _legacy(cls, data):
        """ Configs saved before sources had `kind` were Donchian; before `min_stop_bp` had no floor. """
        if isinstance(data, dict):
            data = dict(data)
            src = data.get("source")
            if isinstance(src, dict) and "kind" not in src:
                data["source"] = {**src, "kind": "donchian"}
            brk = data.get("broker")
            if isinstance(brk, dict) and "min_stop_bp" not in brk:
                data["broker"] = {**brk, "min_stop_bp": 0.0}
            # a saved config (it has every field of its time) from before `exclude` excluded nothing
            if "exclude" not in data and "keep_steps" in data:
                data["exclude"] = ()
        return data

    @field_validator("symbols")
    @classmethod
    def _upper(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if not v:
            raise ValueError("need at least one symbol")
        return tuple(dict.fromkeys(s.upper() for s in v))

    @field_validator("policies")
    @classmethod
    def _policies(cls, v: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
        for d in v:
            if d.get("kind") not in POLICIES:
                raise ValueError(f"unknown policy kind {d.get('kind')!r} (known: {sorted(POLICIES)})")
        return v

    def policy_objects(self) -> list[RulePolicy]:
        if not self.policies:
            return default_policies()
        out = []
        for d in self.policies:
            args = {k: v for k, v in d.items() if k != "kind"}
            out.append(POLICIES[d["kind"]](**args))
        return out

    @property
    def side_value(self) -> int:
        return {"both": 0, "long": 1, "short": -1}[self.sides]

    def excluded(self) -> pl.Expr:
        """ True for proposal rows (symbol, time) inside an `exclude` window. """
        e = pl.lit(False)
        for sym, start, end in self.exclude:
            a = datetime.fromisoformat(start).replace(tzinfo=UTC)
            b = datetime.fromisoformat(end).replace(tzinfo=UTC)
            e = e | ((pl.col("symbol") == sym.upper()) & (pl.col("time") >= a) & (pl.col("time") < b))
        return e

    def keep_year(self, year: int) -> bool:
        return (not self.years or year in self.years) and year not in self.exclude_years

    @property
    def hash(self) -> str:
        return content_hash(CONFIG_TYPE, self.model_dump(mode="json"))

    def label(self) -> str:
        yrs = "all years" if not self.years else f"{min(self.years)}-{max(self.years)}"
        side = "" if self.sides == "both" else f", {self.sides} only"
        data = "" if self.data == "lake" else f", SYNTHETIC seed {self.synthetic_seed}"
        return f"{self.source.label} on {','.join(self.symbols)} ({yrs}{side}{data})"
