"""Moves a ReplayFeed's clock: step, play, jump to a date."""

from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ..core.bars import LABELS, NEW_YORK
from ..core.feed import ReplayFeed
from ..qt.model import ChartModel


class Player(QObject):
    clockChanged = Signal()
    playingChanged = Signal()
    settingsChanged = Signal()

    def __init__(self, feed: ReplayFeed, charts: ChartModel):
        super().__init__()
        self._feed = feed
        self._charts = charts
        self._step = "15" if "15" in feed.timeframes else feed.timeframes[0]
        self._speed = 2.0                    # steps per second
        self._playing = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        feed.listen(lambda before, reload: self.clockChanged.emit())

    def _tick(self) -> None:
        if not self._charts.busy:            # never run ahead of what's drawn
            self.stepForward()

    @Slot()
    def stepForward(self) -> None:
        self._feed.step(self._step)
        if self._feed.at_end:
            self.pause()

    @Slot()
    def stepBack(self) -> None:
        self.pause()
        self._feed.step_back(self._step)

    @Slot()
    def togglePlay(self) -> None:
        self.pause() if self._playing else self.play()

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

    @Slot(str, result=str)
    def goTo(self, text: str) -> str:
        """Jump to a date, or a date and time, in UTC; returns an error message or ""."""
        try:
            when = datetime.fromisoformat(text.strip())
        except ValueError:
            return "Use a date like 2025-03-12 or 2025-03-12 14:30"
        when = when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when
        first, last = (datetime.fromtimestamp(t, timezone.utc) for t in (self._feed.first, self._feed.last))
        if not first <= when <= last:
            return f"The data runs from {first:%Y-%m-%d} to {last:%Y-%m-%d}"
        self.pause()
        self._feed.seek(int(when.timestamp()))
        return ""

    @Property(str, notify=clockChanged)
    def clockUtc(self) -> str:
        return f"{datetime.fromtimestamp(self._feed.cursor, timezone.utc):%a %d %b %Y  %H:%M} UTC"

    @Property(str, notify=clockChanged)
    def clockNewYork(self) -> str:
        return f"{datetime.fromtimestamp(self._feed.cursor, NEW_YORK):%H:%M} New York"

    @Property(bool, notify=clockChanged)
    def atEnd(self) -> bool:
        return self._feed.at_end

    @Property(bool, notify=playingChanged)
    def playing(self) -> bool:
        return self._playing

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
