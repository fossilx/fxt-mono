"""`charts`: carries messages between the chart page and ChartService, and runs the replay clock."""

from __future__ import annotations

import json
import traceback
from datetime import datetime, timezone

from fxtshell.qt.bridges import ThemeBridge
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ..core.bars import LABELS, NEW_YORK
from ..service import ChartService


class ChartsBridge(QObject):
    # ---- to the page
    reply = Signal(int, str)                 # request id, {"ok": true, "data"} or {"ok": false, "error"}
    event = Signal(str, str)                 # "bars" | "rewind" | "theme", JSON
    # ---- to QML
    clockChanged = Signal()
    playingChanged = Signal()
    settingsChanged = Signal()
    cursorShapeChanged = Signal(str)
    failed = Signal(str)

    def __init__(self, service: ChartService, theme: ThemeBridge):
        super().__init__()
        self._svc = service
        self._feed = service.feed
        self._theme = theme
        self._step = "15"
        self._speed = 2.0                    # steps per second
        self._playing = False
        self._waiting = False                # the page hasn't drawn the last update yet
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        theme.changed.connect(lambda: self.event.emit("theme", json.dumps(theme.web_theme())))

    # ------------------------------------------------------------------ the page

    @Slot(int, str, str)
    def request(self, request_id: int, method: str, params: str) -> None:
        try:
            answer = {"ok": True, "data": self._svc.handle(method, json.loads(params))}
        except Exception as exc:                 # an indicator bug must not take the app down
            traceback.print_exc()
            answer = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        self.reply.emit(request_id, json.dumps(answer))

    @Slot(result=str)
    def themeJson(self) -> str:
        return json.dumps(self._theme.web_theme())

    @Slot()
    def drawn(self) -> None:
        """The page finished with the last update; playback may send the next one."""
        self._waiting = False

    @Slot(str)
    def pageCursor(self, css: str) -> None:
        self.cursorShapeChanged.emit(css)

    @Slot(str)
    def pageError(self, text: str) -> None:
        self.failed.emit(text)

    # ------------------------------------------------------------------ the replay clock

    def _move(self, before: int) -> None:
        """Tell the page the clock moved from `before`."""
        if self._feed.cursor > before:
            self._waiting = True
            self.event.emit("bars", json.dumps(self._svc.updates(before)))
        elif self._feed.cursor < before:         # charts can't take bars back: they reload
            self._waiting = True
            self.event.emit("rewind", json.dumps({"cursor": self._feed.cursor * 1000}))
        self.clockChanged.emit()
        if self._feed.at_end:
            self.pause()

    def _tick(self) -> None:
        if not self._waiting:
            self.stepForward()

    @Slot()
    def stepForward(self) -> None:
        before = self._feed.cursor
        self._feed.step(self._step)
        self._move(before)

    @Slot()
    def stepBack(self) -> None:
        self.pause()
        before = self._feed.cursor
        self._feed.step_back(self._step)
        self._move(before)

    @Slot()
    def play(self) -> None:
        if not self._playing and not self._feed.at_end:
            self._playing = True
            self._timer.start(round(1000 / self._speed))
            self.playingChanged.emit()

    @Slot()
    def pause(self) -> None:
        if self._playing:
            self._playing = False
            self._timer.stop()
            self.playingChanged.emit()

    @Slot()
    def togglePlay(self) -> None:
        self.pause() if self._playing else self.play()

    @Slot(str, result=str)
    def goTo(self, text: str) -> str:
        """Move to a date, or a date and time, in UTC; returns an error message or ""."""
        try:
            when = datetime.fromisoformat(text.strip())
        except ValueError:
            return "Use a date like 2025-03-12 or 2025-03-12 14:30"
        when = when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when
        first, last = (datetime.fromtimestamp(t, timezone.utc) for t in (self._feed.first, self._feed.last))
        if not first <= when <= last:
            return f"The data runs from {first:%Y-%m-%d} to {last:%Y-%m-%d}"
        self.pause()
        before = self._feed.cursor
        self._feed.seek(int(when.timestamp()))
        if self._feed.cursor != before:
            # A long way forward is quicker to load again than to send bar by bar.
            self._waiting = True
            self.event.emit("rewind", json.dumps({"cursor": self._feed.cursor * 1000}))
            self.clockChanged.emit()
        return ""

    @Property(str, notify=clockChanged)
    def clockUtc(self) -> str:
        return f"{datetime.fromtimestamp(self._feed.cursor, timezone.utc):%a %d %b %Y  %H:%M} UTC"

    @Property(str, notify=clockChanged)
    def clockNewYork(self) -> str:
        return f"{datetime.fromtimestamp(self._feed.cursor, NEW_YORK):%H:%M} New York"

    @Property(str, notify=clockChanged)
    def cursorDate(self) -> str:
        return f"{datetime.fromtimestamp(self._feed.cursor, timezone.utc):%Y-%m-%d %H:%M}"

    @Property(bool, notify=clockChanged)
    def atEnd(self) -> bool:
        return self._feed.at_end

    @Property(bool, notify=playingChanged)
    def playing(self) -> bool:
        return self._playing

    @Property("QVariantList", constant=True)
    def steps(self) -> list:
        return [{"value": k, "label": v} for k, v in LABELS.items() if k != "1W"]

    @Property(str, notify=settingsChanged)
    def step(self) -> str:
        return self._step

    @step.setter
    def step(self, value: str) -> None:
        if value in LABELS and value != self._step:
            self._step = value
            self.settingsChanged.emit()

    @Property(float, notify=settingsChanged)
    def speed(self) -> float:
        return self._speed

    @speed.setter
    def speed(self, value: float) -> None:
        self._speed = min(20.0, max(0.2, value))
        self._timer.setInterval(round(1000 / self._speed))
        self.settingsChanged.emit()

    @Property(str, constant=True)
    def sourceName(self) -> str:
        return self._feed.source.name
