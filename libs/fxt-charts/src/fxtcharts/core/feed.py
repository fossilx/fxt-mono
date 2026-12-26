"""What charts read from: the `Feed` protocol, and ReplayFeed, which implements it for past data.

A feed has one "now" (`cursor`, UTC seconds) for all symbols and timeframes and never returns
anything later. A bar shows up once its first base bar is complete, and the newest one keeps forming
until its time is up, as it would live. Any number of charts can follow the same feed.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import numpy as np

from .bars import MINUTE, TIMEFRAMES, Bars, Series, normalize_timeframe
from .source import BarSource, Instrument

# (cursor before the move, True if charts must load again instead of adding what's new)
Listener = Callable[[int, bool], None]


class Feed(Protocol):
    """Everything a ChartModel needs. A live feed would implement the same."""

    name: str
    instruments: dict[str, Instrument]
    timeframes: list[str]
    cursor: int

    def bars(self, symbol: str, tf: str, start: int | None = None, end: int | None = None,
             limit: int | None = None, lead: int = 0) -> Bars: ...

    def changed(self, symbol: str, tf: str, since: int) -> Bars: ...

    def listen(self, listener: Listener) -> Callable[[], None]: ...


def timeframes_for(resolution: int) -> list[str]:
    """The timeframes that can be built from bars of `resolution` seconds: never finer ones."""
    out = []
    for tf, minutes in TIMEFRAMES.items():
        if minutes is None:                              # sessions start at 17:00 New York, on the hour
            ok = resolution <= 3600
        else:
            ok = minutes * MINUTE >= resolution and minutes * MINUTE % resolution == 0
        if ok:
            out.append(tf)
    return out


class ReplayFeed:
    def __init__(self, source: BarSource, cursor: int | None = None, first: int | None = None):
        """`first` keeps the clock from going back further; the bars before it still show as history."""
        self.source = source
        self.name = source.name
        self.resolution = source.resolution
        self.instruments = {i.symbol: i for i in source.instruments()}
        self.timeframes = timeframes_for(source.resolution)
        if not self.instruments:
            raise ValueError(f"{source.name} has no symbols")
        if not self.timeframes:
            raise ValueError(f"{source.name}: no timeframe can be built from {source.resolution}-second bars")
        self._series: dict[tuple[str, str], Series] = {}
        self._listeners: list[Listener] = []
        # The first symbol's bars stand for the market's opening hours when stepping.
        self._calendar = next(iter(self.instruments))
        t = source.bars(self._calendar).time
        self.first, self.last = int(t[0]) + self.resolution, int(t[-1]) + self.resolution
        if first is not None:
            self.first = min(max(self.first, first), self.last)
        self.cursor = self._clamp(cursor if cursor is not None else self.last)

    # ------------------------------------------------------------------ reading

    def series(self, symbol: str, tf: str) -> Series:
        tf = normalize_timeframe(tf)
        if symbol not in self.instruments:
            raise ValueError(f"unknown symbol '{symbol}'")
        if tf not in self.timeframes:
            raise ValueError(f"{self.name} has no {tf} bars")
        key = (symbol, tf)
        if key not in self._series:
            self._series[key] = Series(self.source.bars(symbol), tf)
        return self._series[key]

    def known(self, series: Series, cursor: int) -> int:
        """How many of the symbol's base bars are complete at `cursor`."""
        return int(np.searchsorted(series.base.time, cursor - self.resolution, side="right"))

    def bars(self, symbol: str, tf: str, start: int | None = None, end: int | None = None,
             limit: int | None = None, lead: int = 0) -> Bars:
        """Bars with start <= time <= end (seconds) as of now; `limit` keeps the newest.

        `lead` adds up to that many earlier bars in front, for calculations that need a run-up.
        """
        s = self.series(symbol, tf)
        n = self.known(s, self.cursor)
        k = s.count_at(n)
        times = s.full.time[:k]
        i = 0 if start is None else int(np.searchsorted(times, start))
        j = k if end is None else int(np.searchsorted(times, end, side="right"))
        if limit is not None:
            i = max(i, j - limit)
        i = max(0, i - lead)
        return s.at(n, i)[slice(0, max(0, j - i))]

    def changed(self, symbol: str, tf: str, since: int) -> Bars:
        """Bars that are new or different now, compared with the cursor at `since`."""
        s = self.series(symbol, tf)
        before, now = self.known(s, since), self.known(s, self.cursor)
        if now <= before:
            return s.full[0:0]
        # the bar that holds the first new base bar
        return s.at(now, int(np.searchsorted(s.first, before, side="right")) - 1)

    def price(self, symbol: str) -> float | None:
        """The last known close."""
        bars = self.bars(symbol, self.timeframes[0], limit=1)
        return float(bars.close[-1]) if len(bars) else None

    # ------------------------------------------------------------------ the clock

    def listen(self, listener: Listener) -> Callable[[], None]:
        """Call `listener` after every move; returns a function that stops it."""
        self._listeners.append(listener)

        def stop() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)
        return stop

    def _clamp(self, cursor: int) -> int:
        return max(self.first, min(int(cursor) // MINUTE * MINUTE, self.last))

    def _move(self, cursor: int, reload: bool) -> int:
        before, self.cursor = self.cursor, self._clamp(cursor)
        if self.cursor != before:
            for listener in list(self._listeners):
                listener(before, reload)
        return self.cursor

    def advance(self, cursor: int) -> int:
        """Move forward to `cursor`; charts add the bars in between."""
        return self._move(max(cursor, self.cursor), reload=False)

    def seek(self, cursor: int) -> int:
        """Jump anywhere; charts load again."""
        return self._move(cursor, reload=True)

    def step(self, tf: str, count: int = 1) -> int:
        """Move to the end of the current `tf` bar (or `count` bars on); closed hours are skipped."""
        s = self.series(self._calendar, tf)
        n = self.known(s, self.cursor)
        if n >= len(s.base):
            return self.cursor
        b = int(np.searchsorted(s.first, n, side="right")) - 1       # the bar the next base bar is in
        b = min(b + count - 1, len(s.first) - 1)
        return self.advance(int(s.base.time[s.stop[b] - 1]) + self.resolution)

    def step_back(self, tf: str) -> int:
        """Move to where the newest `tf` bar opened."""
        return self.seek(self.previous(tf))

    def previous(self, tf: str) -> int:
        """Where step_back(tf) would go."""
        s = self.series(self._calendar, tf)
        n = self.known(s, self.cursor)
        first = int(s.first[max(0, s.count_at(n) - 1)])
        return self._clamp(int(s.base.time[first - 1]) + self.resolution if first else self.first)

    @property
    def at_end(self) -> bool:
        return self.cursor >= self.last
