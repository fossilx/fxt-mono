"""`home` in QML: the lists of sources and sessions, and the session that is open.

Slots that can fail return the message to show, or "".
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from PySide6.QtCore import Property, QObject, Signal, Slot

from fxtshell.settings.schema import describe

from ..app import ReplayApp
from ..sessions import SessionError
from ..sources import SourceError
from .session import SessionBridge

EXPECTED = (SessionError, SourceError, OSError)


class HomeBridge(QObject):
    sourcesChanged = Signal()
    sessionsChanged = Signal()
    currentChanged = Signal()
    sourceChanged = Signal(str)              # slug: its source has other settings now; ask which to use
    message = Signal(str)

    def __init__(self, replay: ReplayApp):
        super().__init__()
        self._app = replay
        self._current: SessionBridge | None = None

    def _try(self, action: Callable[[], object]) -> str:
        try:
            action()
            return ""
        except EXPECTED as exc:
            return str(exc)

    # ------------------------------------------------------------------ sources

    @Property("QVariantList", constant=True)
    def sourceTypes(self) -> list:
        return [{"id": t.id, "name": t.name, "description": t.description,
                 "fields": [f.model_dump() for f in describe(t.Params)],
                 "defaults": t.Params().model_dump(mode="json")} for t in self._app.sources.types.values()]

    @Property("QVariantList", notify=sourcesChanged)
    def sources(self) -> list:
        types = self._app.sources.types
        return [{"id": c.id, "name": c.name, "type": c.type,
                 "typeName": types[c.type].name if c.type in types else c.type, "params": c.params}
                for c in self._app.sources.configs]

    @Property(str, constant=True)
    def warning(self) -> str:
        return self._app.sources.warning or ""

    @Slot(str, str, result="QVariantMap")
    def testSource(self, type: str, params: str) -> dict:
        try:
            return {"ok": True, "text": self._app.test(type, json.loads(params))}
        except EXPECTED as exc:
            return {"ok": False, "text": str(exc)}

    @Slot(str, str, str, str, result=str)
    def saveSource(self, source_id: str, name: str, type: str, params: str) -> str:
        """An empty id adds a new one."""
        if not name.strip():
            return "Give the source a name."
        values, store = json.loads(params), self._app.sources
        problem = self._try(lambda: store.update(source_id, name, values) if source_id else store.add(name, type, values))
        self.sourcesChanged.emit()
        return problem

    @Slot(str)
    def removeSource(self, source_id: str) -> None:
        self._app.sources.remove(source_id)
        self.sourcesChanged.emit()

    # ------------------------------------------------------------------ sessions

    @Property("QVariantList", notify=sessionsChanged)
    def sessions(self) -> list:
        out = []
        for s in self._app.sessions.list():
            row = {"slug": s.slug, "name": s.slug, "problem": s.problem or "", "progress": s.progress,
                   "source": "", "range": "", "clock": "", "symbols": ""}
            if s.spec is not None:
                last = datetime.fromtimestamp(s.spec.end, UTC) - timedelta(seconds=1)
                row |= {"name": s.spec.name, "source": s.spec.source.name,
                        "range": f"{datetime.fromtimestamp(s.spec.start, UTC):%d %b %Y} to {last:%d %b %Y}",
                        "clock": f"{datetime.fromtimestamp(s.clock / 1000, UTC):%d %b %Y %H:%M} UTC",
                        "symbols": ", ".join(dict.fromkeys(c.symbol for c in s.spec.charts))}
            out.append(row)
        return out

    @Slot(str, result=str)
    def freeSlug(self, name: str) -> str:
        return self._app.free_slug(name) if name.strip() else ""

    @Slot(str, result="QVariantMap")
    def choices(self, source_id: str) -> dict:
        try:
            return {"problem": "", **self._app.choices(source_id)}
        except EXPECTED as exc:
            return {"problem": str(exc), "symbols": [], "years": {}, "timeframes": [], "currencies": []}

    @Slot(str, str, result="QVariantList")
    def missingRates(self, source_id: str, currency: str) -> list:
        try:
            return self._app.missing_rates(source_id, currency)
        except EXPECTED:
            return []

    @Slot(str, result=str)
    def createSession(self, form: str) -> str:
        """Create it and open it."""
        made: list[str] = []
        problem = self._try(lambda: made.append(self._app.create(json.loads(form))))
        if made:
            self.sessionsChanged.emit()
            self.openSession(made[0], False)
        return problem

    @Slot(str, str, bool, result=str)
    def duplicateSession(self, slug: str, name: str, trades: bool) -> str:
        if not name.strip():
            return "Give the copy a name."
        problem = self._try(lambda: self._app.sessions.duplicate(slug, name, trades=trades))
        self.sessionsChanged.emit()
        return problem

    @Slot(str)
    def deleteSession(self, slug: str) -> None:
        if problem := self._try(lambda: self._app.sessions.delete(slug)):
            self.message.emit(problem)
        self.sessionsChanged.emit()

    # ------------------------------------------------------------------ the open session

    @Slot(str)
    def askToOpen(self, slug: str) -> None:
        """Open it, unless its source changed: then the user chooses first."""
        try:
            problem = self._app.source_problem(slug)
        except EXPECTED as exc:
            self.message.emit(str(exc))
            return
        if problem == "changed":
            self.sourceChanged.emit(slug)
            return
        self.openSession(slug, False)
        if problem == "missing" and self._current is not None:
            self.message.emit("This session's source is no longer in your list. It uses its own copy of the settings.")

    @Slot(str, bool)
    def openSession(self, slug: str, new_settings: bool) -> None:
        self.closeSession()
        try:
            session = self._app.open(slug, new_settings=new_settings)
        except EXPECTED as exc:
            self.message.emit(str(exc))
            return
        self._current = SessionBridge(session, self)
        self.currentChanged.emit()

    @Property(QObject, notify=currentChanged)
    def current(self) -> QObject | None:
        return self._current

    @Slot()
    def closeSession(self) -> None:
        old, self._current = self._current, None
        if old is None:
            return
        old.player.pause()
        self.currentChanged.emit()                       # the screen goes first: it is bound to `old`
        old.shut()
        old.deleteLater()
        self.sessionsChanged.emit()

    def shut(self) -> None:
        """At exit. The window still shows the session, so only its file is closed."""
        if self._current is not None:
            self._current.player.pause()
            self._current.shut()
