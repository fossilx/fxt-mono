#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.pipeline.spec`

An experiment, declared: which data and which component (with which settings)
fills each role. Usually a TOML file next to the project's code:

    name    = "cusum_follow_gbm"
    symbols = ["EURJPY"]

    [sampler]
    type   = "sampler/cusum"              # kind/name, optionally @version (default: latest)
    params = { h = 3.0 }

    [labeler]
    type   = "labeler/triple_barrier"
    params = { k = 1.0, vertical_bars = 48, side_rule = "follow" }

    [weighting]
    type = "weighting/uniqueness"

    [[features]]
    type = "feature_group/baseline"

    [cv]
    type   = "cv/walk_forward"
    params = { first_test_year = 2016, lockbox_year = 2024 }

    [model]
    type = "model/gbm"

    [sizer]
    type = "sizer/above_prior"

    [backtest]
    type = "backtest/simple"

Every reference is resolved and validated when the spec is loaded, so a typo
or a wrong kind fails before anything is built. `spec_hash()` covers the data
and every resolved config (not the name or description).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

import fxtlab.research.components
from fxtlake.core.hashing import content_hash
from fxtlab.research.core import ComponentConfig, ComponentError, Kind, components

__all__ = ["ROLE_KINDS", "ComponentRef", "ExperimentSpec"]

#: role -> the kind that can fill it
ROLE_KINDS: dict[str, Kind] = {
    "sampler": Kind.SAMPLER, "labeler": Kind.LABELER, "weighting": Kind.WEIGHTING,
    "features": Kind.FEATURE_GROUP, "cv": Kind.CV, "model": Kind.MODEL, "sizer": Kind.SIZER,
    "backtest": Kind.BACKTEST,
}


class ComponentRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    type: str = Field(description='"kind/name" or "kind/name@version"')
    params: dict[str, Any] = Field(default_factory=dict)

    def resolve(self, expected: Kind | None = None) -> ComponentConfig:
        ref = self.type
        if "/" not in ref:
            raise ValueError(f"component type {ref!r}: expected 'kind/name[@version]'")
        kind, rest = ref.split("/", 1)
        name, _, version = rest.partition("@")
        if expected is not None and kind != expected.value:
            raise ValueError(f"{ref}: a {expected.value} is needed here, not a {kind}")
        try:
            cls = components.get(kind, name, int(version) if version else None)
        except ComponentError as exc:                  # a TypeError; specs report ValueErrors
            raise ValueError(str(exc)) from None
        return cls.model_validate(self.params)

    @classmethod
    def of(cls, cfg: ComponentConfig) -> ComponentRef:
        """ The exact reference (pinned version) for a config. """
        return cls(type=cfg.typeid(), params=cfg.payload())


class ExperimentSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    description: str = ""
    source: str = "dukascopy"
    market: str = "forex"
    symbols: tuple[str, ...]
    quote_interval: str = "1HOUR"
    purpose: Literal["trial", "control"] = "trial"

    sampler: ComponentRef
    labeler: ComponentRef
    weighting: ComponentRef
    features: tuple[ComponentRef, ...] = ()
    cv: ComponentRef
    model: ComponentRef
    sizer: ComponentRef
    backtest: ComponentRef

    _configs: dict[str, ComponentConfig] = PrivateAttr(default_factory=dict)

    @field_validator("name")
    @classmethod
    def _slug(cls, v: str) -> str:
        if not v or not v[0].isalpha() or not v.replace("_", "").replace("-", "").isalnum():
            raise ValueError(f"experiment name {v!r}: letters, digits, '_', '-', starting with a letter")
        return v

    @field_validator("symbols")
    @classmethod
    def _symbols(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        if not v or len(set(v)) != len(v):
            raise ValueError("symbols: at least one, no duplicates")
        return tuple(sorted(v))

    @model_validator(mode="after")
    def _resolve(self) -> ExperimentSpec:
        out: dict[str, ComponentConfig] = {}
        for role in ("sampler", "labeler", "weighting", "cv", "model", "sizer", "backtest"):
            out[role] = getattr(self, role).resolve(ROLE_KINDS[role])
        for ref in self.features:
            cfg = ref.resolve(Kind.FEATURE_GROUP)
            role = f"features.{cfg.name}"
            if role in out:
                raise ValueError(f"feature group {cfg.name} listed twice")
            out[role] = cfg
        self._configs = out
        return self

    #! ---- loading ----------------------------------------------------------------------
    @classmethod
    def from_toml(cls, path: Path | str) -> ExperimentSpec:
        with open(path, "rb") as f:
            return cls.model_validate(tomllib.load(f))

    @classmethod
    def from_configs(cls, name: str, symbols, *, sampler, labeler, weighting, cv, model, sizer, backtest,
                     features=(), **kw) -> ExperimentSpec:
        """ Build a spec from config objects (notebooks). """
        R = ComponentRef.of
        return cls(name=name, symbols=tuple(symbols), sampler=R(sampler), labeler=R(labeler),
                   weighting=R(weighting), features=tuple(R(f) for f in features), cv=R(cv), model=R(model),
                   sizer=R(sizer), backtest=R(backtest), **kw)

    #! ---- resolved ---------------------------------------------------------------------
    def configs(self) -> dict[str, ComponentConfig]:
        """ role -> resolved config (features as `features.<group name>`). """
        return dict(self._configs)

    def feature_configs(self) -> list[ComponentConfig]:
        return [c for r, c in self._configs.items() if r.startswith("features.")]

    @property
    def strategy_id(self) -> str:
        c = self._configs
        return f"{c['sampler'].label()}_{c['labeler'].side_rule}"

    def spec_hash(self) -> str:
        return content_hash("ExperimentSpec@1", {
            "source": self.source, "market": self.market, "symbols": list(self.symbols),
            "quote_interval": self.quote_interval, "purpose": self.purpose,
            "configs": {r: [c.typeid(), c.config_hash()] for r, c in sorted(self._configs.items())},
        })
