"""ChartModel: the Python half of a `ChartWorkspace` in QML. One model per chart view."""

from __future__ import annotations

import json
import traceback
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from ..core.feed import Feed
from ..core.source import Instrument
from ..indicators import IndicatorError
from ..layout import StartLayout
from ..marks import Line, Marker, group
from ..service import ChartService

WEB_PAGE = Path(__file__).parent.parent / "assets" / "web" / "index.html"


class ChartModel(QObject):
    """Shows `feed` and follows its clock.

    `layout`   what layoutChanged gave you last time; None opens `start` instead
    """

    # ---- for the app
    layoutChanged = Signal(str)              # the workspace changed: save this string
    lineDragged = Signal(str, str, float)    # group, line id, price: while the mouse moves
    lineMoved = Signal(str, str, float)      # group, line id, price: the user let go
    lineClicked = Signal(str, str)           # group, line id
    activeChanged = Signal()                 # another chart was selected, or it changed symbol or timeframe
    busyChanged = Signal()
    rangeShown = Signal(str)                 # the answer to show_range: "" or why no chart shows it, "symbol" or "far"
    failed = Signal(str)                     # something to tell the user
    wanted = Signal(str)                     # a chart asks for an instrument of offer(); answer with supply()

    # ---- between the model and the page
    reply = Signal(int, str)                 # request id, {"ok": true, "data"} or {"ok": false, "error"}
    event = Signal(str, str)                 # "bars" | "reload" | "theme" | "marks" | "shortcuts" | "range" | "latest" | "restart" |
                                             # "offer" | "supply", JSON
    cursorShapeChanged = Signal(str)
    pageSaved = Signal()                     # ready to be loaded again

    def __init__(self, feed: Feed, layout: str | None = None, start: StartLayout | None = None,
                 parent: QObject | None = None):
        super().__init__(parent)
        self.service = ChartService(feed, layout, start)
        self._theme = "{}"
        self._busy = False
        self._active = (self.service.start.charts[0].symbol, self.service.start.charts[0].timeframe)
        self._shortcuts: dict[str, tuple[dict, Callable[[], None]]] = {}
        self._stop_listening = feed.listen(self._feed_moved)

    def close(self) -> None:
        """Stop following the feed."""
        self._stop_listening()

    # ------------------------------------------------------------------ for the app

    def set_lines(self, name: str, symbol: str, lines: Sequence[Line] = (), markers: Sequence[Marker] = ()) -> None:
        """Add or replace a group of lines and markers. It shows on every chart of `symbol`."""
        if symbol not in self.service.feed.instruments:
            raise ValueError(f"unknown symbol '{symbol}'")
        self.service.marks[name] = group(name, symbol, lines, markers)
        self._send_group(name)

    def clear_lines(self, name: str) -> None:
        if self.service.marks.pop(name, None) is not None:
            self._send_group(name)

    def offer(self, instruments: Iterable[Instrument]) -> None:
        """Let the user choose from these as well. The feed gets one only when a chart asks for it: see `wanted`."""
        self.event.emit("offer", json.dumps(self.service.offer(instruments)))

    def supply(self, symbol: str, problem: str = "") -> None:
        """The answer to `wanted`, whenever it is ready: the feed has the instrument now, or why it never will."""
        self.event.emit("supply", json.dumps({"symbol": symbol, "problem": problem}))
        if not problem and symbol == self.activeSymbol:
            self.activeChanged.emit()

    def show_range(self, symbol: str, start: int, end: int) -> None:
        """Scroll every chart of `symbol` to a stretch of time (UTC seconds), with some room around it. Charts
        with too many bars since then stay where they are. `rangeShown` follows."""
        self.event.emit("range", json.dumps({"symbol": symbol, "from": start * 1000, "to": end * 1000}))

    def show_latest(self) -> None:
        """Take the charts that show_range moved back to the newest bar."""
        self.event.emit("latest", "{}")

    def restart(self) -> None:
        """Load the page again, with its layout, after `indicators.set_added`."""
        self.event.emit("restart", "{}")

    def add_shortcut(self, keys: str, label: str, callback: Callable[[], None], category: str = "App") -> None:
        """A key that works while a chart has the focus ("shift+arrowright"). Call before the view loads."""
        key_id = f"app.{len(self._shortcuts)}"
        self._shortcuts[key_id] = ({"id": key_id, "keys": keys, "label": label, "category": category}, callback)

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        """The page hasn't drawn the last move yet. Playback should wait instead of piling up."""
        return self._busy

    @Property(str, notify=activeChanged)
    def activeSymbol(self) -> str:
        return self._active[0]

    @Property(str, notify=activeChanged)
    def activeTimeframe(self) -> str:
        return self._active[1]

    # ------------------------------------------------------------------ feed -> page

    def _set_busy(self, busy: bool) -> None:
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()

    def _feed_moved(self, before: int, reload: bool) -> None:
        self._set_busy(True)
        if reload:
            self.event.emit("reload", "{}")
        else:
            self.event.emit("bars", json.dumps(self.service.updates(before)))

    def _send_group(self, name: str) -> None:
        g = self.service.marks.get(name)
        self.event.emit("marks", json.dumps(g.payload() if g else {"group": name, "symbol": None}))

    # ------------------------------------------------------------------ page -> app

    @Property(QUrl, constant=True)
    def pageUrl(self) -> QUrl:
        return QUrl.fromLocalFile(str(WEB_PAGE))

    @Slot(int, str, str)
    def request(self, request_id: int, method: str, params: str) -> None:
        try:
            answer = {"ok": True, "data": self.service.handle(method, json.loads(params))}
        except IndicatorError as exc:
            answer = {"ok": False, "error": str(exc)}
        except Exception as exc:                 # an indicator bug must not take the app down
            traceback.print_exc()
            answer = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        self.reply.emit(request_id, json.dumps(answer))

    @Slot(str)
    def setTheme(self, theme_json: str) -> None:
        """Called by the QML component, with `theme.webJson()` from fxt-shell."""
        self._theme = theme_json
        self.event.emit("theme", theme_json)

    @Slot(result=str)
    def setup(self) -> str:
        """What the page needs before anything else."""
        return json.dumps({"theme": json.loads(self._theme), "shortcuts": [s for s, _ in self._shortcuts.values()]})

    @Slot()
    def drawn(self) -> None:
        self._set_busy(False)

    @Slot(str)
    def saveLayout(self, layout: str) -> None:
        self.service.layout = layout
        self.layoutChanged.emit(layout)

    @Slot(str)
    def shortcut(self, key_id: str) -> None:
        self._shortcuts[key_id][1]()

    @Slot(str, str)
    def activeChart(self, symbol: str, timeframe: str) -> None:
        if (symbol, timeframe) != self._active:
            self._active = (symbol, timeframe)
            self.activeChanged.emit()

    @Slot(str, str, float)
    def dragged(self, name: str, line: str, price: float) -> None:
        self.lineDragged.emit(name, line, price)

    @Slot(str, str, float)
    def dropped(self, name: str, line: str, price: float) -> None:
        self.lineMoved.emit(name, line, price)
        # The app decides: whatever it now says is the line's price, a refused move included.
        self._send_group(name)

    @Slot(str, str)
    def clicked(self, name: str, line: str) -> None:
        self.lineClicked.emit(name, line)

    @Slot(str)
    def rangeAnswer(self, problem: str) -> None:
        self.rangeShown.emit(problem)

    @Slot(str)
    def want(self, symbol: str) -> None:
        if symbol in self.service.feed.instruments:
            self.supply(symbol)
        elif symbol in self.service.offered:
            self.wanted.emit(symbol)
        else:
            self.supply(symbol, "There is no such symbol.")

    @Slot()
    def readyToRestart(self) -> None:
        self._set_busy(True)                     # until it has drawn
        self.pageSaved.emit()

    @Slot(str)
    def pageCursor(self, css: str) -> None:
        self.cursorShapeChanged.emit(css)

    @Slot(str)
    def pageError(self, text: str) -> None:
        self.failed.emit(text)
