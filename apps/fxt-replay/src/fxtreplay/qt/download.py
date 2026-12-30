"""Runs something that downloads in the background and says how far it is."""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from ..sources import Cancelled, Report, SourceError


class Download(QObject):
    changed = Signal()
    finished = Signal()                      # look at `cancelled`, `failed` and `result`
    _progress = Signal(float, str)           # from the other thread to this one
    _ended = Signal()

    def __init__(self, work: Callable[[Report], Any], title: str, parent: QObject):
        super().__init__(parent)
        self.title = title
        self.text = ""
        self.done = 0.0
        self.stopping = self.cancelled = False
        self.failed = ""
        self.result: Any = None              # what `work` returned
        self._work = work
        self._stop = threading.Event()
        self._progress.connect(self._moved)
        self._ended.connect(self._finish)

    def start(self) -> None:
        # A daemon, so that a plugin that hangs can't keep the app from closing.
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self.stopping = True
        self.changed.emit()

    @Slot(float, str)
    def _moved(self, done: float, text: str) -> None:
        if (done, text) != (self.done, self.text):
            self.done, self.text = done, text
            self.changed.emit()

    @Slot()
    def _finish(self) -> None:
        self.cancelled = self.cancelled or self.stopping       # too late to save any time, but still a no
        self.finished.emit()

    # ---- in the other thread

    def _report(self, done: float, text: str) -> None:
        if self._stop.is_set():
            raise Cancelled
        self._progress.emit(done, text)

    def _run(self) -> None:
        try:
            self.result = self._work(self._report)
        except Cancelled:
            self.cancelled = True
        except SourceError as exc:
            self.failed = str(exc)
        except Exception as exc:
            traceback.print_exc()
            self.failed = f"The download failed. {type(exc).__name__}: {exc}"
        try:
            self._ended.emit()
        except RuntimeError:                 # the app has closed meanwhile
            pass
