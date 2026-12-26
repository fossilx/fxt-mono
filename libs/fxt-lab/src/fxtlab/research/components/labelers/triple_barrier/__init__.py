#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.labelers.triple_barrier`

labeler/triple_barrier@1: upper/lower barriers at ±k·√N·vol around price_t0, a
vertical barrier N hourly bars later; whichever price touches first decides the
label. Ported from v1's `TripleBarrierLabeler` (+ `with_side`; research_v1, removed).

    touch.py   barriers + first touch (side-agnostic, cached: follow and fade share it)
    side.py    side rule -> outcome, meta-label, target

The touch pass is the expensive part (a scan of 1MIN bars), so it's a private
cache (spec §6.3) keyed by the parameters that affect it: changing `side_rule`,
`target` or `timeout_positive_is_win` reuses the scan.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal

import polars as pl
from pydantic import Field, field_validator, model_validator

from fxtlake.derived.bars import INTERVALS
from fxtlab.research.core import Bars, InputDecl, Inputs, Kind, Upstream, component

from ..base import LabelerConfig, TargetKind
from .side import OUTCOME_CLASSES, side_labels
from .touch import SCAN_COLUMNS, barrier_bands, event_barriers, first_touches

__all__ = ["OUTCOME_CLASSES", "TripleBarrierLabeler"]

TOUCH_FIELDS = ("price", "interval", "scan_interval", "k", "k_lower", "vertical_bars",
                "vol_span", "vol_warmup", "vol_floor")


@component(kind="labeler", name="triple_barrier", version=1)
class TripleBarrierLabeler(LabelerConfig):
    """ Barriers at ±k·√N·vol around the entry price and a vertical barrier N bars
        later; the first one price touches decides the label. """

    k: float = Field(1.0, gt=0, description="upper barrier half-width, in horizon-sigmas")
    k_lower: float | None = Field(None, gt=0, description="lower barrier half-width; None = k")
    vertical_bars: int = Field(48, ge=1, description="horizon, in bars of data (weekends don't count)")
    vol_span: int = Field(24, ge=1, description="EWMA span of squared returns, bars")
    vol_warmup: int = Field(24, ge=0, description="bars before vol is defined")
    vol_floor: float = Field(1e-6, gt=0, description="lower bound on vol")
    price: str = Field("mid_close", description="bar column the barriers are placed on")
    interval: str = Field("1HOUR", description="bars for vol, barriers and the vertical clock")
    scan_interval: str | None = Field("1MIN", description="bars scanned for touches; None = `interval`")
    target: Literal["meta", "outcome", "return"] = Field(
        "meta", description="meta: pt=1 (binary); outcome: sl/timeout/pt (multiclass); return (regression)")
    timeout_positive_is_win: bool = Field(False, description="count a timeout with a positive return as a win")

    @field_validator("interval", "scan_interval")
    @classmethod
    def _known_interval(cls, v: str | None) -> str | None:
        if v is not None and v not in INTERVALS:
            raise ValueError(f"unknown bar interval {v!r}; known: {', '.join(INTERVALS)}")
        return v

    @model_validator(mode="after")
    def _scan_is_finer(self):
        if self.scan_interval is not None and (
                INTERVALS[self.scan_interval].seconds > INTERVALS[self.interval].seconds):
            raise ValueError("scan_interval can't be coarser than interval")
        return self

    #! ---- declared interface ---------------------------------------------------
    def target_kind(self) -> TargetKind:
        return {"meta": "binary", "outcome": "multiclass", "return": "regression"}[self.target]

    def classes(self) -> tuple[str, ...]:
        return OUTCOME_CLASSES if self.target == "outcome" else ()

    @property
    def scan(self) -> str:
        return self.scan_interval or self.interval

    def requires(self) -> tuple[InputDecl, ...]:
        hourly_cols = ("time", self.price) + (SCAN_COLUMNS[1:] if self.scan == self.interval else ())
        decls: list[InputDecl] = [Upstream("events", Kind.SAMPLER),
                                  Bars(self.interval, tuple(dict.fromkeys(hourly_cols)))]
        if self.scan != self.interval:
            decls.append(Bars(self.scan, SCAN_COLUMNS))
        return tuple(decls)

    def touch_params(self) -> dict[str, Any]:
        """ The settings the touch pass depends on (its cache key). """
        return {"labeler": self.typeid(), **{f: getattr(self, f) for f in TOUCH_FIELDS}}

    def bands(self, hourly: pl.DataFrame) -> pl.DataFrame:
        """ Where the barriers would sit for an entry at every bar close: t, vol, upper, lower
            (for plots; `hourly` = bars with `time` and the price column). """
        return barrier_bands(hourly, price=self.price, width=timedelta(seconds=INTERVALS[self.interval].seconds),
                             k=self.k, k_lower=self.k_lower, vertical_bars=self.vertical_bars,
                             vol_span=self.vol_span, vol_warmup=self.vol_warmup, vol_floor=self.vol_floor)

    def label(self) -> str:
        lo = "" if self.k_lower is None else f"_kl{self.k_lower:g}"
        return f"tb_k{self.k:g}{lo}_n{self.vertical_bars}"


def compute_touches(events: pl.DataFrame, hourly: pl.DataFrame, scan: pl.DataFrame,
                    cfg: TripleBarrierLabeler) -> pl.DataFrame:
    bands = cfg.bands(hourly)
    return first_touches(events, event_barriers(events, bands, cfg.vertical_bars), scan)


@TripleBarrierLabeler.implementation
def label(inputs: Inputs, cfg: TripleBarrierLabeler) -> pl.DataFrame:
    events = inputs.upstream("events")

    def scan_pass() -> pl.DataFrame:
        hourly = inputs.bars(cfg.interval)
        scan = hourly if cfg.scan == cfg.interval else inputs.bars(cfg.scan)
        return compute_touches(events, hourly, scan, cfg)

    touches = inputs.cached("touches", cfg.touch_params(), scan_pass)
    return side_labels(touches, cfg.rule().apply(pl.col("direction")), target=cfg.target,
                       timeout_positive_is_win=cfg.timeout_positive_is_win)
#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
