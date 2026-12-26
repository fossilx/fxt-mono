"""Period helpers. The forex week is defined in New York time and stored in UTC."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .model import TimeRange

NEW_YORK = ZoneInfo("America/New_York")
FX_ROLL = time(17, 0)          # forex day boundary: 17:00 New York


def ny_at(d: date, t: time = FX_ROLL) -> datetime:
    """A New York wall-clock time on date ``d``, converted to UTC (DST-aware)."""
    return datetime.combine(d, t, tzinfo=NEW_YORK).astimezone(timezone.utc)


def _monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def forex_week(monday: date) -> TimeRange:
    """The forex week containing ``monday``: Sunday 17:00 -> Friday 17:00 New York."""
    if monday.weekday() != 0:
        raise ValueError(f"{monday} is not a Monday")
    return TimeRange(start=ny_at(monday - timedelta(days=1)), end=ny_at(monday + timedelta(days=4)))


def forex_weeks(first: date, last: date) -> list[TimeRange]:
    """Forex weeks whose Monday falls in the weeks of ``first`` .. ``last`` (inclusive)."""
    if last < first:
        raise ValueError("last must not be before first")
    weeks: list[TimeRange] = []
    monday = _monday_of(first)
    end_monday = _monday_of(last)
    while monday <= end_monday:
        weeks.append(forex_week(monday))
        monday += timedelta(days=7)
    return weeks


def week_monday(week: TimeRange) -> date:
    """The Monday inside a forex week (its start is Sunday evening New York time)."""
    return (week.start.astimezone(NEW_YORK) + timedelta(days=1)).date()


def week_id(week: TimeRange) -> str:
    """ISO week of the Monday inside the forex week, e.g. ``2024-W07``."""
    year, num, _ = week_monday(week).isocalendar()
    return f"{year}-W{num:02d}"


def fx_session_start(t: datetime) -> datetime:
    """Start (UTC) of the forex trading day that contains ``t``."""
    local = t.astimezone(NEW_YORK)
    d = local.date() if local.time() >= FX_ROLL else local.date() - timedelta(days=1)
    return ny_at(d)


def is_fx_market_open(t: datetime) -> bool:
    """False between Friday 17:00 and Sunday 17:00 New York."""
    local = t.astimezone(NEW_YORK)
    wd, tt = local.weekday(), local.time()
    if wd == 4 and tt >= FX_ROLL:
        return False
    if wd == 5:
        return False
    if wd == 6 and tt < FX_ROLL:
        return False
    return True


def fx_sessions(start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    """(start, end) in UTC of the forex sessions overlapping [start, end). Sessions start Sun..Thu."""
    out: list[tuple[datetime, datetime]] = []
    d = fx_session_start(start).astimezone(NEW_YORK).date()
    while True:
        s = ny_at(d)
        if s >= end:
            break
        if d.weekday() in (6, 0, 1, 2, 3):
            out.append((s, ny_at(d + timedelta(days=1))))
        d += timedelta(days=1)
    return out


def fx_bar_times(step: timedelta, daily: bool, start: datetime, end: datetime) -> list[datetime]:
    """Expected bar open times in [start, end) from the market calendar alone (no data).

    Matches the bar convention of the data sources (spec 30): intraday bars are aligned to
    UTC multiples of ``step`` and labelled with their first real bar (so a session's first bar
    is labelled with the session open); daily bars are labelled with the session start.
    Used to give charts a time axis past the visibility limit without revealing prices.
    """
    secs = int(step.total_seconds())
    buckets: dict[int, int] = {}              # UTC bucket start -> first market time inside it
    for s, e in fx_sessions(start, end):
        epoch, stop = int(s.timestamp()), int(e.timestamp())
        if daily:
            buckets[epoch] = epoch
            continue
        t = epoch - epoch % secs
        while t < stop:
            first = max(t, epoch)             # a bucket can straddle the session roll
            buckets[t] = min(buckets.get(t, first), first)
            t += secs
    times = (datetime.fromtimestamp(v, timezone.utc) for v in buckets.values())
    return sorted(t for t in times if start <= t < end)
