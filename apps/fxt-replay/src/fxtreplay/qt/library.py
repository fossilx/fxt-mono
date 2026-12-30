"""Everything the charts can show besides what the session has: the symbols of all sources, fetched when chosen."""

from __future__ import annotations

import threading
import traceback

from PySide6.QtCore import QObject, Signal, Slot

from fxtcharts import ChartModel

from ..app import ReplayApp
from ..sessions import ReplaySession
from .download import Download


class Library(QObject):
    noted = Signal(str)
    problem = Signal(str)
    changed = Signal()
    _listed = Signal(object, object)         # from the other thread to this one

    def __init__(self, replay: ReplayApp, session: ReplaySession, charts: ChartModel, parent: QObject):
        super().__init__(parent)
        self._app, self._session, self._charts = replay, session, charts
        self._jobs: dict[str, Download] = {}
        self._told: set[str] = set()                     # problems with sources, once each
        self._listed.connect(self._offer)
        charts.wanted.connect(self._want)
        self.list()

    def list(self) -> None:
        """Ask all sources what they have. In the background: one may be on a slow disk or the web."""
        threading.Thread(target=self._list, daemon=True).start()

    def _list(self) -> None:
        try:
            found, problems = self._app.library(self._session)
        except Exception as exc:
            traceback.print_exc()
            found, problems = [], [f"The sources can't be listed. {type(exc).__name__}: {exc}"]
        try:
            self._listed.emit(found, problems)
        except RuntimeError:                             # the session has closed meanwhile
            pass

    @Slot(object, object)
    def _offer(self, found: list, problems: list[str]) -> None:
        self._charts.offer(found)
        for problem in problems:
            if problem not in self._told:
                self._told.add(problem)
                self.noted.emit(problem)

    # ---- one symbol

    def _want(self, id: str) -> None:
        if id in self._jobs:
            return
        name = self._app.name_of(self._session, id)
        job = self._jobs[id] = Download(lambda report: self._app.fetch(self._session, id, report), name, self)
        job.changed.connect(self.changed)
        job.finished.connect(lambda: self._got(id))
        job.start()
        self.changed.emit()

    def _got(self, id: str) -> None:
        job = self._jobs.pop(id)
        job.deleteLater()
        if job.cancelled:                                # the session is closing
            return
        if not job.failed:
            self._session.add(job.result)
            what = "to trade and on the charts" if id in self._session.data.tradable else "for reference"
            self.noted.emit(f"{job.title} was added to this session, {what}.")
        else:
            self.problem.emit(f"{job.title} can't be shown. {job.failed}")
        self.changed.emit()
        self._charts.supply(id, job.failed)

    @property
    def text(self) -> str:
        """What is being fetched, for the status bar."""
        return ", ".join(f"Getting {j.title} {j.done:.0%}" for j in self._jobs.values())

    def shut(self) -> None:
        for job in self._jobs.values():
            job.stop()
