#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual_studies/p01_breakouts: config

    cfg = BreakoutConfig(symbols=("GBPJPY",), cross_symbols=("EURJPY", "USDJPY"), open="london")
    cfg = cfg.model_copy(update={"open": "Europe/London 07:00"})
    cfg.open_time  -> OpenTime(name="london_0700", tz="Europe/London", time="07:00")
    cfg.hash       -> short content hash; the results folder name

Everything that changes the numbers is in here, so a batch run is just a list
of configs. All windows and horizons are in minutes.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from fxtlake.core.hashing import content_hash

from ..common.sessions import OpenTime

__all__ = ["BreakoutConfig", "CONFIG_TYPE"]

CONFIG_TYPE = "manual_studies/breakouts@1"


class BreakoutConfig(BaseModel):
    """ One event study. Defaults follow the plan agreed for the London open. """
    model_config = ConfigDict(frozen=True, extra="forbid")

    #!-- data
    #: pairs studied: one row per (symbol, day)
    symbols: tuple[str, ...] = ("GBPJPY",)
    #: pairs whose pre-window is added to every row as x_<SYM>_* features (not studied themselves);
    #: the studied symbols are cross features for each other too
    cross_symbols: tuple[str, ...] = ("EURJPY", "USDJPY")
    #: () = every year the first symbol has in the lake
    years: tuple[int, ...] = ()
    interval: str = "1MIN"
    source: str = "dukascopy"
    market: str = "forex"

    #!-- the event
    #: a preset name (see sessions.OPENS) or "<Area/City> HH:MM"
    open: str = "london"
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)

    #!-- pre-window (before t0)
    pre_windows: tuple[int, ...] = (30, 60, 120)
    #: the box is the high/low of this many minutes before t0
    box_minutes: int = 60
    atr_days: int = 14
    #: drop an event when a window has fewer than this share of its minutes
    min_coverage: float = Field(0.8, gt=0, le=1)

    #!-- post-window (from t0)
    horizons: tuple[int, ...] = (5, 15, 30, 60, 120, 240)
    hit_pips: tuple[float, ...] = (10, 20, 30, 50)
    #: per-minute path saved for plots, from -max(pre_windows) to +max(horizons)
    keep_paths: bool = True

    #!-- analysis + rigor
    #: strength buckets of |pre return|: quantiles fitted on training years
    str_bins: int = Field(3, ge=1, le=10)
    #: first holdout year; None = the last ~30% of years (at least one)
    holdout_from: int | None = None
    n_shuffles: int = Field(200, ge=20)
    fdr: float = Field(0.10, gt=0, lt=1)
    #: cost per round trip: "bar" = the t0 bar's mean spread; or a fixed number of pips
    spread: Literal["bar"] | float = "bar"
    #: the forward horizon and pre window the cross-pair model and strategy tables focus on
    model_horizon: int = 60
    seed: int = 0

    @field_validator("symbols", "cross_symbols")
    @classmethod
    def _upper(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(s.upper() for s in v)

    @field_validator("open")
    @classmethod
    def _open(cls, v: str) -> str:
        OpenTime.parse(v)
        return v

    @field_validator("pre_windows", "horizons")
    @classmethod
    def _sorted(cls, v: tuple[int, ...]) -> tuple[int, ...]:
        if not v or any(x <= 0 for x in v):
            raise ValueError("need positive minutes")
        return tuple(sorted(set(v)))

    @model_validator(mode="after")
    def _check(self) -> BreakoutConfig:
        if not self.symbols:
            raise ValueError("need at least one symbol")
        if self.model_horizon not in self.horizons:
            raise ValueError(f"model_horizon {self.model_horizon} must be one of horizons {self.horizons}")
        return self

    #!-- derived
    @property
    def open_time(self) -> OpenTime:
        return OpenTime.parse(self.open)

    @property
    def all_symbols(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(self.symbols + self.cross_symbols))

    @property
    def max_horizon(self) -> int:
        return max(self.horizons)

    @property
    def hash(self) -> str:
        return content_hash(CONFIG_TYPE, self.model_dump(mode="json"))

    def label(self) -> str:
        return f"{','.join(self.symbols)} @ {self.open_time}"
