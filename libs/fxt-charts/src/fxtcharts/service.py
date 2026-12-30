"""ChartService: everything the chart page may ask for, as JSON-ready values. No Qt.

The Qt model passes requests through unchanged; a websocket server for a browser or phone version
could do the same.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import asdict
from typing import Any

import numpy as np

from . import indicators
from .core.bars import TIMEFRAMES, normalize_timeframe
from .core.feed import Feed, timeframes_for
from .core.source import Instrument
from .indicators.base import warmup
from .layout import ChartSpec, StartLayout
from .marks import MarkGroup


def _json_values(x: np.ndarray) -> list[float | None]:
    return [round(v, 8) if math.isfinite(v) else None for v in x.tolist()]


def _seconds(ms: float | None) -> int | None:
    return None if ms is None else int(ms // 1000)


def _usual(timeframes: list[str]) -> str:
    """What a chart opens with when nothing better is known."""
    return "60" if "60" in timeframes else timeframes[0]


class ChartService:
    def __init__(self, feed: Feed, layout: str | None = None, start: StartLayout | None = None):
        self.feed = feed
        self.layout = layout                                # the saved workspace, as the page wrote it
        self.start = self._usable(start or StartLayout())
        self.marks: dict[str, MarkGroup] = {}
        self.watched: set[tuple[str, str]] = set()          # (symbol, timeframe) on screen
        self.offered: dict[str, Instrument] = {}            # what the feed doesn't have, but the app may get
        self._methods: dict[str, Callable[..., Any]] = {
            "hello": self.hello, "bars": self.bars, "watch": self.watch, "indicator": self.indicator,
            "count": self.count,
        }

    def _usable(self, start: StartLayout) -> StartLayout:
        """Every cell filled, with symbols and timeframes this feed really has."""
        def usable(c: ChartSpec) -> ChartSpec:
            symbol = c.symbol if c.symbol in self.feed.instruments else next(iter(self.feed.instruments))
            tfs = self.feed.timeframes_of(symbol)
            return ChartSpec(symbol, c.timeframe if c.timeframe in tfs else _usual(tfs), c.indicators)
        charts = [usable(c) for c in start.charts]
        first = charts[0] if charts else usable(ChartSpec("", ""))
        while len(charts) < start.rows * start.cols:
            charts.append(ChartSpec(first.symbol, first.timeframe))
        return StartLayout(start.rows, start.cols, tuple(charts))

    def handle(self, method: str, params: dict[str, Any]) -> Any:
        if method not in self._methods:
            raise ValueError(f"unknown request '{method}'")
        return self._methods[method](**params)

    # ------------------------------------------------------------------ requests

    def hello(self) -> dict[str, Any]:
        return {
            "source": self.feed.name,
            "symbols": [self._symbol(i) for i in self.feed.instruments.values()],
            "offered": self.offer(self.offered.values())["symbols"],
            "timeframes": self._timeframes(),
            "indicators": indicators.catalog(),
            "layout": self.layout,
            "start": asdict(self.start),
            "marks": [g.payload() for g in self.marks.values()],
        }

    def _symbol(self, i: Instrument) -> dict[str, Any]:
        tfs = timeframes_for(i.resolution)
        return {"id": i.id, "ticker": i.symbol, "source": i.source, "name": i.source_name or i.source, "description": i.description, "type": i.kind,
                "pip": i.pip, "tick": 10 ** -i.digits, "digits": i.digits, "timezone": i.timezone, "hours": i.hours,
                "timeframes": tfs, "usual": _usual(tfs)}

    def offer(self, instruments: Iterable[Instrument]) -> dict[str, Any]:
        """Symbols that can be chosen although the feed doesn't have them yet."""
        self.offered = {i.id: i for i in instruments if i.id not in self.feed.instruments and timeframes_for(i.resolution)}
        return {"symbols": [self._symbol(i) for i in self.offered.values()], "timeframes": self._timeframes()}

    def _timeframes(self) -> list[str]:
        """All that any symbol has, from short to long."""
        used = {tf for r in {i.resolution for i in self.offered.values()} for tf in timeframes_for(r)}
        return [tf for tf in TIMEFRAMES if tf in used or tf in self.feed.timeframes]

    def bars(self, symbol: str, tf: str, start: int | None = None, end: int | None = None,
             limit: int | None = None) -> list[list[float]]:
        """Bars opening between `start` and `end` (ms); never past the feed's cursor."""
        return self.feed.bars(symbol, tf, _seconds(start), _seconds(end), limit).rows()

    def count(self, symbol: str, tf: str, start: int) -> int:
        """How many bars there are from `start` (ms) until now."""
        return len(self.feed.bars(symbol, tf, _seconds(start)))

    def watch(self, series: list[list[str]]) -> None:
        """Replace the list of [symbol, timeframe] pairs that get updates."""
        self.watched = {(s, normalize_timeframe(tf)) for s, tf in series}

    def indicator(self, id: str, symbol: str, tf: str, params: dict[str, Any], start: int, end: int,
                  since: int | None = None) -> dict[str, Any]:
        """Values for the bars from `start` to `end` (ms), or only from `since` on.

        The calculation always begins at the same bar, so an update matches a full answer exactly.
        """
        bars = self.feed.bars(symbol, tf, _seconds(start), _seconds(end), lead=warmup(id, params))
        values = indicators.run(id, params, bars)
        skip = int(np.searchsorted(bars.time, (start if since is None else max(start, since)) // 1000))
        return {"time": (bars.time[skip:] * 1000).tolist(),
                "values": {k: _json_values(v[skip:]) for k, v in values.items()}}

    # ------------------------------------------------------------------ updates

    def updates(self, since: int) -> dict[str, Any]:
        """What changed on the watched series since the cursor stood at `since` (seconds)."""
        out = {}
        for symbol, tf in sorted(self.watched):
            rows = self.feed.changed(symbol, tf, since).rows()
            if rows:
                out[f"{symbol}|{tf}"] = rows
        return {"cursor": self.feed.cursor * 1000, "bars": out}
