"""Core value types shared by every layer. No Qt imports allowed in core/."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("datetimes must be timezone-aware (UTC)")
    return value.astimezone(timezone.utc)


class TimeRange(BaseModel):
    """Half-open UTC range [start, end)."""

    model_config = ConfigDict(frozen=True)

    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return _require_utc(value)

    @model_validator(mode="after")
    def _ordered(self) -> TimeRange:
        if self.start >= self.end:
            raise ValueError(f"empty or inverted range: {self.start} >= {self.end}")
        return self

    def contains(self, t: datetime) -> bool:
        return self.start <= t < self.end


class Phase(StrEnum):
    ANALYSIS = "analysis"
    REVEAL = "reveal"


class Side(StrEnum):
    """Which panel of a row: the analysis panel or the reveal panel."""

    ANALYSIS = "analysis"
    REVEAL = "reveal"


class PeriodStatus(StrEnum):
    PENDING = "pending"
    ANALYZED = "analyzed"      # analysis submitted, reveal in progress
    COMPLETE = "complete"      # reveal finished ("Next" pressed)


class OrderMode(StrEnum):
    IN_ORDER = "in_order"
    SHUFFLED = "shuffled"


class Period(BaseModel):
    """One step of a session. The strategy defines all of it."""

    model_config = ConfigDict(frozen=True)

    id: str
    label: str
    analysis: TimeRange
    reveal: TimeRange

    @model_validator(mode="after")
    def _windows_touch(self) -> Period:
        if self.reveal.start != self.analysis.end:
            raise ValueError(f"period {self.id}: reveal must start at the cutoff (analysis.end)")
        return self

    @property
    def cutoff(self) -> datetime:
        return self.analysis.end
