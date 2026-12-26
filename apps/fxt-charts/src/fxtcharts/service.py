"""ChartService: everything a chart front end may ask for, as JSON-ready values. No Qt.

The Qt bridge passes requests through unchanged; a websocket server for a browser or phone version
could do the same.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from . import indicators
from .core.bars import LABELS, normalize_timeframe
from .core.feed import ReplayFeed
from .indicators.base import warmup


def _json_values(x: np.ndarray) -> list[float | None]:
    return [None if v != v else round(v, 8) for v in x.tolist()]


class ChartService:
    def __init__(self, feed: ReplayFeed, state_file: Path | None = None):
        self.feed = feed
        self.state_file = state_file
        self.watched: set[tuple[str, str]] = set()          # (symbol, timeframe) on screen
        self._methods: dict[str, Callable[..., Any]] = {
            "hello": self.hello, "bars": self.bars, "watch": self.watch, "indicator": self.indicator,
            "load_state": self.load_state, "save_state": self.save_state,
        }

    def handle(self, method: str, params: dict[str, Any]) -> Any:
        if method not in self._methods:
            raise ValueError(f"unknown request '{method}'")
        return self._methods[method](**params)

    # ------------------------------------------------------------------ requests

    def hello(self) -> dict[str, Any]:
        return {
            "source": self.feed.source.name,
            "symbols": [{"ticker": i.symbol, "description": i.description, "type": i.kind, "pip": i.pip,
                         "tick": 10 ** -i.digits} for i in self.feed.instruments.values()],
            "timeframes": list(LABELS),
            "indicators": indicators.catalog(),
            "cursor": self.feed.cursor * 1000,
        }

    def bars(self, symbol: str, tf: str, start: int | None = None, end: int | None = None,
             limit: int | None = None) -> list[list[float]]:
        """Bars opening between `start` and `end` (ms); never past the replay cursor."""
        def seconds(ms):
            return None if ms is None else int(ms // 1000)
        return self.feed.bars(symbol, tf, seconds(start), seconds(end), limit).rows()

    def watch(self, series: list[list[str]]) -> None:
        """Replace the list of [symbol, timeframe] pairs that get updates."""
        self.watched = {(s, normalize_timeframe(tf)) for s, tf in series}

    def indicator(self, id: str, symbol: str, tf: str, params: dict[str, Any], start: int, end: int,
                  since: int | None = None) -> dict[str, Any]:
        """Values for the bars from `start` to `end` (ms), or only from `since` on.

        The calculation always begins at the same bar, so an update matches a full answer exactly.
        """
        s = self.feed.series(symbol, tf)
        first = int(np.searchsorted(s.full.time, start // 1000))
        lead = min(first, warmup(id, params))
        bars = self.feed.bars(symbol, tf, int(s.full.time[first - lead]) if len(s.full) else None, end // 1000)
        values = indicators.run(id, params, bars)
        skip = int(np.searchsorted(bars.time, (start if since is None else max(start, since)) // 1000))
        return {"time": (bars.time[skip:] * 1000).tolist(),
                "values": {k: _json_values(v[skip:]) for k, v in values.items()}}

    # ---- the saved workspace: layout, charts, indicators, drawings
    def load_state(self) -> str | None:
        if self.state_file is None or not self.state_file.exists():
            return None
        try:
            text = self.state_file.read_text(encoding="utf-8")
            json.loads(text)
            return text
        except (OSError, ValueError):
            return None

    def save_state(self, state: str) -> None:
        if self.state_file is None:
            return
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(state, encoding="utf-8")
        tmp.replace(self.state_file)

    # ------------------------------------------------------------------ updates

    def updates(self, since: int) -> dict[str, Any]:
        """What changed on the watched series since the cursor stood at `since` (seconds)."""
        out = {}
        for symbol, tf in sorted(self.watched):
            rows = self.feed.changed(symbol, tf, since).rows()
            if rows:
                out[f"{symbol}|{tf}"] = rows
        return {"cursor": self.feed.cursor * 1000, "bars": out}
