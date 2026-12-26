"""The demo's stand-in for trades: an entry, a stop and a target per idea, nothing more.

It shows the split between app and library: the charts report "line `stop` of `idea-1` was moved to
1.0820"; everything about what that means is decided here.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..core.feed import ReplayFeed
from ..marks import Line, Marker
from ..qt.model import ChartModel


@dataclass(frozen=True)
class Idea:
    name: str
    symbol: str
    side: int                          # +1 long, -1 short
    time: int
    entry: float
    stop: float
    target: float


class Ideas(QObject):
    changed = Signal()
    message = Signal(str)

    def __init__(self, feed: ReplayFeed, charts: ChartModel):
        super().__init__()
        self._feed = feed
        self._charts = charts
        self._ideas: dict[str, Idea] = {}
        self._count = 0
        self._log: list[str] = []
        charts.lineDragged.connect(self._dragged)
        charts.lineMoved.connect(self._moved)

    def _pip(self, symbol: str) -> float:
        return self._feed.instruments[symbol].pip

    def _show(self, idea: Idea) -> None:
        def pips(price: float) -> str:
            return f"{(price - idea.entry) * idea.side / self._pip(idea.symbol):+.1f} pips"
        long = idea.side > 0
        self._charts.set_lines(idea.name, idea.symbol, [
            Line("entry", idea.entry, "Long" if long else "Short", "@accent"),
            Line("stop", idea.stop, f"Stop {pips(idea.stop)}", "@negative", "dashed", draggable=True),
            Line("target", idea.target, f"Target {pips(idea.target)}", "@positive", "dashed", draggable=True),
        ], [Marker("entry", idea.time, idea.entry, "up" if long else "down", "@accent")])

    @Slot(int)
    def add(self, side: int) -> None:
        symbol = self._charts.activeSymbol
        price, digits = self._feed.price(symbol), self._feed.instruments[symbol].digits
        room = 30 * self._pip(symbol) * side
        self._count += 1
        idea = Idea(f"idea-{self._count}", symbol, side, self._feed.cursor - 1, price,
                    round(price - room, digits), round(price + 2 * room, digits))
        self._ideas[idea.name] = idea
        self._show(idea)
        self.changed.emit()

    @Slot(str)
    def remove(self, name: str) -> None:
        if self._ideas.pop(name, None):
            self._charts.clear_lines(name)
            self.changed.emit()

    def _dragged(self, name: str, line: str, price: float) -> None:
        if name in self._ideas:
            self._show(replace(self._ideas[name], **{line: price}))      # only the texts follow the mouse

    def _moved(self, name: str, line: str, price: float) -> None:
        idea = self._ideas.get(name)
        if idea is None:
            return
        now = self._feed.price(idea.symbol)
        wrong_side = (now - price) * idea.side <= 0 if line == "stop" else (price - now) * idea.side <= 0
        if wrong_side:                                                   # refused: the line goes back
            self.message.emit(f"The {line} must stay on its own side of the current price")
        else:
            self._log.insert(0, f"{idea.symbol} {line}: {getattr(idea, line)} → {price}")
            self._ideas[name] = idea = replace(idea, **{line: price})
        self._show(idea)
        self.changed.emit()

    @Property("QVariantList", notify=changed)
    def items(self) -> list:
        out = []
        for i in self._ideas.values():
            risk, reward = (i.entry - i.stop) * i.side, (i.target - i.entry) * i.side
            out.append({"name": i.name, "symbol": i.symbol, "side": "Long" if i.side > 0 else "Short",
                        "ratio": f"{reward / risk:.1f} : 1" if risk > 0 else "no risk"})
        return out

    @Property("QVariantList", notify=changed)
    def log(self) -> list:
        return self._log[:8]
