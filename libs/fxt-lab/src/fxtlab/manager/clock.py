#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.clock`: local clock times for session rules

    clock_minutes("02:30")               -> 150 (minutes after local midnight)
    span_minutes(1140, 120)              -> 420 (19:00 -> 02:00 wraps past midnight)
    in_window(m, start, end)             -> True when start <= m < end on a 24h clock (wraps)
    local_minute(t_us, "America/New_York") -> minute of the local day at an epoch-us time

Session rules (`sources.session_box`, `policies.SessionExit`) are written in a
market's local time ("19:00 New York"), so DST moves them in UTC with the market.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

__all__ = ["clock_minutes", "span_minutes", "in_window", "local_minute", "check_clock"]

DAY_MINUTES = 1440


def clock_minutes(text: str) -> int:
    """ "HH:MM" (24h) -> minutes after midnight. Raises ValueError on anything else. """
    try:
        hh, mm = text.split(":")
        h, m = int(hh), int(mm)
    except ValueError:
        raise ValueError(f"expected a clock time 'HH:MM', got {text!r}") from None
    if not (0 <= h < 24 and 0 <= m < 60) or len(mm) != 2:
        raise ValueError(f"expected a clock time 'HH:MM', got {text!r}")
    return h * 60 + m


def check_clock(text: str) -> str:
    """ Pydantic-friendly validator: returns `text` if it's a valid 'HH:MM'. """
    clock_minutes(text)
    return text


def span_minutes(start: int, end: int) -> int:
    """ Minutes from `start` to `end` going forward on a 24h clock (0 when equal). """
    return (end - start) % DAY_MINUTES


def in_window(minute: int, start: int, end: int) -> bool:
    """ start <= minute < end on a 24h clock; the window may wrap past midnight. """
    return span_minutes(start, minute) < span_minutes(start, end)


@lru_cache(maxsize=16)
def _zone(tz: str) -> ZoneInfo:
    return ZoneInfo(tz)


def local_minute(t_us: int, tz: str) -> int:
    """ Minute of the local day (0..1439) in `tz` at epoch microseconds `t_us`. """
    t = datetime.fromtimestamp(t_us / 1e6, tz=UTC).astimezone(_zone(tz))
    return t.hour * 60 + t.minute
