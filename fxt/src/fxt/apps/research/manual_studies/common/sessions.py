#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual_studies`: session open times

    op = OPENS["london"]                                # OpenTime(name, tz, time)
    op = OpenTime.parse("Europe/London 07:30")          # anything else
    t0 = event_times(op, date(2020, 1, 1), date(2024, 12, 31))
    t0.columns -> date (local), t0 (UTC datetime)

An "open" is a wall-clock time in a time zone, so DST is handled by the zone:
London 08:00 is 08:00 UTC in winter and 07:00 UTC in summer. One event per
local weekday (Mon-Fri by default). Holidays are dropped later, when there is
no bar at t0.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import polars as pl
from pydantic import BaseModel, ConfigDict, field_validator

__all__ = ["OpenTime", "OPENS", "event_times"]


class OpenTime(BaseModel):
    """ A local wall-clock time that marks an event, e.g. the London open. """
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    tz: str
    time: str  # "HH:MM"

    @field_validator("tz")
    @classmethod
    def _tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (KeyError, ValueError) as e:  # ZoneInfoNotFoundError is a KeyError
            raise ValueError(f"unknown time zone {v!r}") from e
        return v

    @field_validator("time")
    @classmethod
    def _time(cls, v: str) -> str:
        return time.fromisoformat(v).strftime("%H:%M")

    @property
    def local_time(self) -> time:
        return time.fromisoformat(self.time)

    def utc(self, d: date) -> datetime:
        """ The event on local date `d`, in UTC. """
        return datetime.combine(d, self.local_time, tzinfo=ZoneInfo(self.tz)).astimezone(UTC)

    @classmethod
    def parse(cls, spec: str, name: str | None = None) -> OpenTime:
        """ "london" (a preset) or "<Area/City> HH:MM". """
        if spec in OPENS:
            return OPENS[spec]
        tz, _, hhmm = spec.strip().rpartition(" ")
        if not tz:
            raise ValueError(f"expected a preset {sorted(OPENS)} or '<Area/City> HH:MM', got {spec!r}")
        return cls(name=name or f"{tz.split('/')[-1].lower()}_{hhmm.replace(':', '')}", tz=tz, time=hhmm)

    def __str__(self) -> str:
        return f"{self.name} ({self.time} {self.tz})"


#: common opens; times are the usual "session open" conventions, change freely
OPENS: dict[str, OpenTime] = {o.name: o for o in [
    OpenTime(name="sydney", tz="Australia/Sydney", time="08:00"),
    OpenTime(name="tokyo", tz="Asia/Tokyo", time="09:00"),
    OpenTime(name="frankfurt", tz="Europe/Berlin", time="08:00"),
    OpenTime(name="london", tz="Europe/London", time="08:00"),
    OpenTime(name="new_york", tz="America/New_York", time="08:00"),
    OpenTime(name="ny_equities", tz="America/New_York", time="09:30"),
]}


def event_times(op: OpenTime, start: date, end: date, weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)) -> pl.DataFrame:
    """ One row per local date in [start, end] whose weekday is in `weekdays` (Mon = 0). """
    rows: list[tuple[date, datetime]] = []
    d = start
    while d <= end:
        if d.weekday() in weekdays:
            rows.append((d, op.utc(d)))
        d += timedelta(days=1)
    return pl.DataFrame(rows, schema={"date": pl.Date, "t0": pl.Datetime("us", "UTC")}, orient="row")
