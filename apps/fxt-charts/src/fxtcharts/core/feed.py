"""ReplayFeed: every chart reads from here, and here only knows the past.

One clock (`cursor`) covers all symbols and timeframes. A bar is visible once its first minute is
over, and the newest one keeps forming until its time is up, as it would on a live feed.
"""

from __future__ import annotations

import numpy as np

from .bars import MINUTE, Bars, Series, normalize_timeframe
from .source import BarSource


class ReplayFeed:
    def __init__(self, source: BarSource, cursor: int | None = None):
        self.source = source
        self.instruments = {i.symbol: i for i in source.instruments()}
        if not self.instruments:
            raise ValueError(f"{source.name} has no symbols")
        self._series: dict[tuple[str, str], Series] = {}
        # The first symbol's minutes stand for the market's opening hours when stepping.
        self._calendar = next(iter(self.instruments))
        t = source.minutes(self._calendar).time
        self.first, self.last = int(t[0]) + MINUTE, int(t[-1]) + MINUTE
        self.cursor = self.first
        self.seek(cursor if cursor is not None else self.last)

    # ------------------------------------------------------------------ reading

    def series(self, symbol: str, tf: str) -> Series:
        tf = normalize_timeframe(tf)
        if symbol not in self.instruments:
            raise ValueError(f"unknown symbol '{symbol}'")
        key = (symbol, tf)
        if key not in self._series:
            self._series[key] = Series(self.source.minutes(symbol), tf)
        return self._series[key]

    @staticmethod
    def known(series: Series, cursor: int) -> int:
        """How many of the symbol's minutes are complete at `cursor`."""
        return int(np.searchsorted(series.minutes.time, cursor - MINUTE, side="right"))

    def bars(self, symbol: str, tf: str, start: int | None = None, end: int | None = None,
             limit: int | None = None) -> Bars:
        """Bars with start <= time <= end (seconds) as of the cursor; `limit` keeps the newest."""
        s = self.series(symbol, tf)
        n = self.known(s, self.cursor)
        k = s.count_at(n)
        times = s.full.time[:k]
        i = 0 if start is None else int(np.searchsorted(times, start))
        j = k if end is None else int(np.searchsorted(times, end, side="right"))
        if limit is not None:
            i = max(i, j - limit)
        return s.at(n, i)[slice(0, max(0, j - i))]

    def changed(self, symbol: str, tf: str, since: int) -> Bars:
        """Bars that are new or different now, compared with the cursor at `since`."""
        s = self.series(symbol, tf)
        before, now = self.known(s, since), self.known(s, self.cursor)
        if now <= before:
            return s.full[0:0]
        # the bar that holds the first new minute
        return s.at(now, int(np.searchsorted(s.first, before, side="right")) - 1)

    # ------------------------------------------------------------------ the clock

    def seek(self, cursor: int) -> int:
        self.cursor = max(self.first, min(int(cursor) // MINUTE * MINUTE, self.last))
        return self.cursor

    def step(self, tf: str, count: int = 1) -> int:
        """Move to the end of the current `tf` bar (or `count` bars on); closed hours are skipped."""
        s = self.series(self._calendar, tf)
        n = self.known(s, self.cursor)
        if n >= len(s.minutes):
            return self.cursor
        b = int(np.searchsorted(s.first, n, side="right")) - 1       # the bar the next minute is in
        b = min(b + count - 1, len(s.first) - 1)
        return self.seek(int(s.minutes.time[s.stop[b] - 1]) + MINUTE)

    def step_back(self, tf: str) -> int:
        """Move to where the newest `tf` bar opened."""
        s = self.series(self._calendar, tf)
        n = self.known(s, self.cursor)
        first = int(s.first[max(0, s.count_at(n) - 1)])
        return self.seek(int(s.minutes.time[first - 1]) + MINUTE if first else self.first)

    @property
    def at_end(self) -> bool:
        return self.cursor >= self.last
