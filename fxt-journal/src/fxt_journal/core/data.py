"""Bar sources and the visibility-enforcing DataView (spec 30)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Protocol

import polars as pl

BAR_SCHEMA = {
    "time": pl.Datetime("us", "UTC"),     # bar open
    "end": pl.Datetime("us", "UTC"),      # bar close (explicit: daily bars vary with DST)
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Float64,
}


class Interval(StrEnum):
    """Bar size."""

    M1 = "1M"
    M5 = "5M"
    M15 = "15M"
    H1 = "1H"
    H4 = "4H"
    D1 = "1D"

    @property
    def nominal(self) -> timedelta:
        return {
            Interval.M1: timedelta(minutes=1),
            Interval.M5: timedelta(minutes=5),
            Interval.M15: timedelta(minutes=15),
            Interval.H1: timedelta(hours=1),
            Interval.H4: timedelta(hours=4),
            Interval.D1: timedelta(days=1),
        }[self]


class BarSource(Protocol):
    def bars(self, symbol: str, interval: Interval, start: datetime, end: datetime,
             seed: int | None = None) -> pl.DataFrame:
        """Bars whose open time is in UTC [start, end). Columns: BAR_SCHEMA.
        `seed` only matters to generated sources (synthetic data); real sources ignore it."""


class VisibilityViolation(PermissionError):
    """A request reached past what the current phase may see."""


class DataView:
    """A BarSource seen through a visibility limit. Panels only ever get one of these."""

    def __init__(self, source: BarSource, limit: datetime):
        if limit.tzinfo is None:
            raise ValueError("limit must be timezone-aware")
        self._source = source
        self.limit = limit.astimezone(timezone.utc)

    def bars(self, symbol: str, interval: Interval, start: datetime, end: datetime,
             seed: int | None = None) -> pl.DataFrame:
        if end > self.limit:
            raise VisibilityViolation(f"requested data up to {end.isoformat()}, "
                                      f"but visibility ends at {self.limit.isoformat()}")
        df = self._source.bars(symbol, interval, start, end, seed=seed)
        # bar-close rule: a bar is visible only once it has closed by the limit
        return df.filter(pl.col("end") <= self.limit)
