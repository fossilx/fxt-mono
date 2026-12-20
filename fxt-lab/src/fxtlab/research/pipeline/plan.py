#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.pipeline.plan`

What an experiment needs, per symbol, before anything runs: each stage's
config hash, the artifact key it would be stored under, its upstream keys, and
whether it's already built in the research root. Pure apart from listing files.

    p = plan(spec, research, source)
    p.table()                      # symbol, role, typeid, config_hash, artifact_key, built
    p.missing()                    # steps run_experiment would build
"""

from __future__ import annotations

from dataclasses import dataclass, field

import polars as pl

from fxtlab.research.core import ComponentConfig, DataSource, Research, SymbolKey, plan_key

from .spec import ExperimentSpec

__all__ = ["Plan", "PlanStep", "plan"]


@dataclass(frozen=True)
class PlanStep:
    symbol: SymbolKey
    role: str
    config: ComponentConfig
    upstream: dict[str, str] = field(default_factory=dict)
    key: str = ""
    built: bool = False


@dataclass(frozen=True)
class Plan:
    spec: ExperimentSpec
    steps: tuple[PlanStep, ...]

    def missing(self) -> list[PlanStep]:
        return [s for s in self.steps if not s.built]

    def key(self, symbol: str, role: str) -> str:
        return next(s.key for s in self.steps if s.symbol.symbol == symbol and s.role == role)

    def table(self) -> pl.DataFrame:
        return pl.DataFrame([{"symbol": s.symbol.symbol, "role": s.role, "typeid": s.config.typeid(),
                              "config_hash": s.config.config_hash(), "artifact_key": s.key,
                              "upstream": ", ".join(f"{r}={k}" for r, k in s.upstream.items()),
                              "built": s.built} for s in self.steps])


def plan(spec: ExperimentSpec, research: Research, source: DataSource) -> Plan:
    cfg = spec.configs()
    steps = []
    for sym in spec.symbols:
        ds = SymbolKey(source=spec.source, market=spec.market, symbol=sym)

        def step(role: str, c: ComponentConfig, upstream: dict[str, str] | None = None,
                 ds: SymbolKey = ds) -> PlanStep:
            up = upstream or {}
            key = plan_key(c, source, up)
            s = PlanStep(ds, role, c, up, key, bool(research.files(c.kind, key, ds)))
            steps.append(s)
            return s

        ev = step("events", cfg["sampler"])
        lab = step("labels", cfg["labeler"], {"events": ev.key})
        step("weights", cfg["weighting"], {"labels": lab.key})
        for f in spec.feature_configs():
            step(f"features.{f.name}", f)
    return Plan(spec, tuple(steps))
