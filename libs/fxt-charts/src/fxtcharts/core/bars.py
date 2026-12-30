"""Bar arrays, timeframes, and building coarser bars from finer ones.

Conventions match fxt-journal: times are UTC and mark a bar's open, intraday buckets are
UTC-aligned and labelled with their first real bar, daily bars are forex sessions (17:00 to 17:00
New York) and weekly bars run from the Sunday open to the Friday close. Monthly bars hold the daily
bars that end in a calendar month and are labelled with its first day.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import cache
from zoneinfo import ZoneInfo

import numpy as np

NEW_YORK = ZoneInfo("America/New_York")
MINUTE = 60
DAY = 86_400

# Keys are the chart library's own notation; values are minutes for intraday timeframes.
TIMEFRAMES: dict[str, int | None] = {
    "1": 1, "5": 5, "15": 15, "30": 30, "60": 60, "240": 240, "1D": None, "1W": None, "1M": None,
}
LABELS = {"1": "1m", "5": "5m", "15": "15m", "30": "30m", "60": "1H", "240": "4H", "1D": "1D", "1W": "1W",
          "1M": "1M"}


def normalize_timeframe(tf: str) -> str:
    """"D", "W" and "M" are the library's short spellings of "1D", "1W" and "1M"."""
    tf = {"D": "1D", "W": "1W", "M": "1M"}.get(tf, tf)
    if tf not in TIMEFRAMES:
        raise ValueError(f"unsupported timeframe '{tf}'")
    return tf


@dataclass(frozen=True, slots=True)
class Bars:
    """Columns of equal length, sorted by `time` (UTC seconds, bar open)."""

    time: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray

    def __len__(self) -> int:
        return len(self.time)

    def __getitem__(self, s: slice) -> Bars:
        return Bars(self.time[s], self.open[s], self.high[s], self.low[s], self.close[s], self.volume[s])

    def rows(self) -> list[list[float]]:
        """[[time in ms, open, high, low, close, volume], ...] for the chart page."""
        return [list(r) for r in zip((self.time * 1000).tolist(), self.open.tolist(), self.high.tolist(),
                                     self.low.tolist(), self.close.tolist(), self.volume.tolist())]


@cache
def _ny_offset_on(day: int) -> int:
    """New York's UTC offset (seconds) on a UTC day, read at noon.

    One value per day is enough: clocks change early on Sundays, while the market is closed.
    """
    noon = datetime.fromtimestamp(day * DAY + DAY // 2, timezone.utc)
    return int(noon.astimezone(NEW_YORK).utcoffset().total_seconds())


def new_york_time(time: np.ndarray) -> np.ndarray:
    """`time` as New York wall-clock seconds."""
    days, inverse = np.unique(time // DAY, return_inverse=True)
    return time + np.array([_ny_offset_on(int(d)) for d in days], dtype=np.int64)[inverse]


def bucket_ids(time: np.ndarray, tf: str) -> np.ndarray:
    """A number per bar that is the same for bars belonging to the same `tf` bar."""
    minutes = TIMEFRAMES[tf]
    if minutes is not None:
        return time // (minutes * MINUTE)
    session = (new_york_time(time) + 7 * 3600) // DAY       # 17:00 New York starts the next session
    if tf == "1M":                                          # a session belongs to the day it ends on
        return session.astype("datetime64[D]").astype("datetime64[M]").astype(np.int64)
    return session if tf == "1D" else (session - 4) // 7    # day 4 (1970-01-05) was a Monday


class Series:
    """One symbol at one timeframe, readable at any point in the history of its base bars."""

    def __init__(self, base: Bars, tf: str):
        self.base = base
        self.tf = tf
        ids = bucket_ids(base.time, tf)
        # index of the first base bar in every bar, plus the end
        self.first = np.flatnonzero(np.r_[True, ids[1:] != ids[:-1]][:len(ids)])
        self.stop = np.r_[self.first[1:], len(base)]
        self.full = base if not len(base) else Bars(
            self._times(ids), base.open[self.first],
            np.maximum.reduceat(base.high, self.first), np.minimum.reduceat(base.low, self.first),
            base.close[self.stop - 1], np.add.reduceat(base.volume, self.first),
        )

    def _times(self, ids: np.ndarray) -> np.ndarray:
        if self.tf != "1M":
            return self.base.time[self.first]
        # A month's first session starts the evening before; that time would label March as February.
        return ids[self.first].astype("datetime64[M]").astype("datetime64[s]").astype(np.int64)

    def count_at(self, n: int) -> int:
        """How many bars have started once the first `n` base bars are known."""
        return int(np.searchsorted(self.first, n))

    def at(self, n: int, start: int = 0) -> Bars:
        """Bars from index `start` as they stood when only the first `n` base bars were known.

        The last bar is built from the base bars seen so far, so nothing later can leak into it.
        """
        k = self.count_at(n)
        start = max(0, min(start, k))
        if start == k:
            return self.full[0:0]
        out = Bars(*(np.array(getattr(self.full, c)[start:k]) for c in Bars.__slots__))
        if n < self.stop[k - 1]:                            # still forming
            seen = self.base[slice(int(self.first[k - 1]), n)]
            out.high[-1], out.low[-1] = seen.high.max(), seen.low.min()
            out.close[-1], out.volume[-1] = seen.close[-1], seen.volume.sum()
        return out
