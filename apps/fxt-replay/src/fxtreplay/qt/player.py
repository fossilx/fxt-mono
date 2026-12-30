"""Moves a session's clock: step, play, go to a date. Going back asks first if trades would be undone."""

from __future__ import annotations

from datetime import UTC, datetime

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from fxtcharts import LABELS, ChartModel
from fxtcharts.core.bars import NEW_YORK

from ..sessions import ReplaySession

DAY = 86_400
LONG = 14 * DAY                              # moves longer than this, with trades open, go in pieces


class Player(QObject):
    clockChanged = Signal()
    playingChanged = Signal()
    settingsChanged = Signal()
    travellingChanged = Signal()
    undoAsked = Signal(int)                  # the clock (UTC seconds) that going back to would undo something

    def __init__(self, session: ReplaySession, charts: ChartModel, parent: QObject):
        super().__init__(parent)
        self._session = session
        self._feed = session.feed
        self._charts = charts
        self._step = "15" if "15" in self._feed.timeframes else self._feed.timeframes[0]
        self._speed = 2.0                    # steps per second
        self._playing = False
        self._target: int | None = None      # where a long move is going
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._travel = QTimer(self)
        self._travel.setInterval(10)
        self._travel.timeout.connect(self._go_on)
        self._feed.listen(lambda before, reload: self.clockChanged.emit())

    # ------------------------------------------------------------------ playing

    def _tick(self) -> None:
        if not self._charts.busy:            # never run ahead of what's drawn
            self.stepForward()

    @Slot()
    def stepForward(self) -> None:
        if self._target is not None:
            return
        self._feed.step(self._step)
        if self._feed.at_end:
            self.pause()

    @Slot()
    def stepBack(self) -> None:
        self._back(self._feed.previous(self._step))

    @Slot()
    def togglePlay(self) -> None:
        self.pause() if self._playing else self.play()

    @Slot()
    def play(self) -> None:
        if not self._playing and not self._feed.at_end and self._target is None:
            self._playing = True
            self._timer.start(round(1000 / self._speed))
            self.playingChanged.emit()

    @Slot()
    def pause(self) -> None:
        """Stops a long move too."""
        if self._playing:
            self._playing = False
            self._timer.stop()
            self.playingChanged.emit()
        if self._target is not None:
            self._target = None
            self._travel.stop()
            self.travellingChanged.emit()

    # ------------------------------------------------------------------ going somewhere

    def _back(self, clock: int) -> None:
        self.pause()
        if self._session.undone_by(clock):
            self.undoAsked.emit(clock)
        else:
            self._feed.seek(clock)

    @Slot(int)
    def rewind(self, clock: int) -> None:
        """After the user agreed to undo."""
        self.pause()
        self._feed.seek(clock)

    @Slot(str, result=str)
    def goTo(self, text: str) -> str:
        """Go to a date, or a date and time, in UTC; returns an error message or ""."""
        try:
            when = datetime.fromisoformat(text.strip())
        except ValueError:
            return "Use a date like 2024-03-12 or 2024-03-12 14:30"
        when = when.replace(tzinfo=UTC) if when.tzinfo is None else when
        first, last = (datetime.fromtimestamp(t, UTC) for t in (self._feed.first, self._feed.last))
        if not first <= when <= last:
            return f"This session runs from {first:%Y-%m-%d %H:%M} to {last:%Y-%m-%d %H:%M}"
        clock = int(when.timestamp())
        if clock < self._feed.cursor:
            self._back(clock)
            return ""
        self.pause()
        if clock - self._feed.cursor <= LONG:
            self._feed.advance(clock)                    # adds the bars; a seek loads the charts again
        elif self._session.exposed:
            self._target = clock
            self._travel.start()
            self.travellingChanged.emit()
        else:
            self._feed.seek(clock)
        return ""

    def _go_on(self) -> None:
        if self._target is None or self._charts.busy:
            return
        self._feed.advance(min(self._target, self._feed.cursor + LONG))
        if self._feed.cursor >= self._target:
            self.pause()

    # ------------------------------------------------------------------ for QML

    @Property(str, notify=clockChanged)
    def clockUtc(self) -> str:
        return f"{datetime.fromtimestamp(self._feed.cursor, UTC):%a %d %b %Y  %H:%M} UTC"

    @Property(str, notify=clockChanged)
    def clockNewYork(self) -> str:
        return f"{datetime.fromtimestamp(self._feed.cursor, NEW_YORK):%H:%M} New York"

    @Property(float, notify=clockChanged)
    def progress(self) -> float:
        spec = self._session.spec
        return min(1.0, max(0.0, (self._feed.cursor - spec.start) / (spec.end - spec.start)))

    @Property(bool, notify=clockChanged)
    def atEnd(self) -> bool:
        return self._feed.at_end

    @Property(bool, notify=clockChanged)
    def atStart(self) -> bool:
        return self._feed.cursor <= self._feed.first

    @Property(bool, notify=playingChanged)
    def playing(self) -> bool:
        return self._playing

    @Property(bool, notify=travellingChanged)
    def travelling(self) -> bool:
        """A long move is under way; pause() stops it."""
        return self._target is not None

    @Property("QVariantList", constant=True)
    def steps(self) -> list:
        return [{"value": k, "label": LABELS[k]} for k in self._feed.timeframes if k not in ("1W", "1M")]

    @Property(str, notify=settingsChanged)
    def step(self) -> str:
        return self._step

    @step.setter
    def step(self, value: str) -> None:
        if value in self._feed.timeframes and value != self._step:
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
