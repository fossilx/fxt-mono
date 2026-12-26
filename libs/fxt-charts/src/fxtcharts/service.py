"""ChartService: everything the chart page may ask for, as JSON-ready values. No Qt.

The Qt model passes requests through unchanged; a websocket server for a browser or phone version
could do the same.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

import numpy as np

from . import indicators
from .core.bars import normalize_timeframe
from .core.feed import Feed
from .indicators.base import warmup
from .layout import ChartSpec, StartLayout
from .marks import MarkGroup


def _json_values(x: np.ndarray) -> list[float | None]:
    return [None if v != v else round(v, 8) for v in x.tolist()]


def _seconds(ms: float | None) -> int | None:
    return None if ms is None else int(ms // 1000)


class ChartService:
    def __init__(self, feed: Feed, layout: str | None = None, start: StartLayout | None = None):
        self.feed = feed
        self.layout = layout                                # the saved workspace, as the page wrote it
        self.start = self._usable(start or StartLayout())
        self.marks: dict[str, MarkGroup] = {}
        self.watched: set[tuple[str, str]] = set()          # (symbol, timeframe) on screen
        self._methods: dict[str, Callable[..., Any]] = {
            "hello": self.hello, "bars": self.bars, "watch": self.watch, "indicator": self.indicator,
        }

    def _usable(self, start: StartLayout) -> StartLayout:
        """Every cell filled, with symbols and timeframes this feed really has."""
        tfs = self.feed.timeframes
        fallback = ChartSpec(next(iter(self.feed.instruments)), "60" if "60" in tfs else tfs[0])
        charts = [c if c.symbol in self.feed.instruments and c.timeframe in tfs
                  else ChartSpec(c.symbol if c.symbol in self.feed.instruments else fallback.symbol,
                                 c.timeframe if c.timeframe in tfs else fallback.timeframe, c.indicators)
                  for c in start.charts]
        first = charts[0] if charts else fallback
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
            "symbols": [{"ticker": i.symbol, "description": i.description, "type": i.kind, "pip": i.pip,
                         "tick": 10 ** -i.digits, "digits": i.digits} for i in self.feed.instruments.values()],
            "timeframes": self.feed.timeframes,
            "indicators": indicators.catalog(),
            "layout": self.layout,
            "start": asdict(self.start),
            "marks": [g.payload() for g in self.marks.values()],
        }

    def bars(self, symbol: str, tf: str, start: int | None = None, end: int | None = None,
             limit: int | None = None) -> list[list[float]]:
        """Bars opening between `start` and `end` (ms); never past the feed's cursor."""
        return self.feed.bars(symbol, tf, _seconds(start), _seconds(end), limit).rows()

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
