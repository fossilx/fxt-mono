"""`home` in QML: the lists of sources and sessions, and the session that is open.

Slots that can fail return the message to show, or "".
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from fxtcharts import LABELS
from fxtcharts.core.feed import timeframes_for
from fxtshell.settings.schema import describe

from ..app import ReplayApp, match
from ..plugins import LoadedPlugin, PluginError
from ..sessions import SessionError, SessionSpec
from ..sources import SourceError
from .download import Download
from .session import SessionBridge
from .text import symbol_name

EXPECTED = (SessionError, SourceError, PluginError, OSError)
BUSY = "Prices for another session are being downloaded. Wait for that, or stop it."


class HomeBridge(QObject):
    pluginsChanged = Signal()
    sourcesChanged = Signal()
    sessionsChanged = Signal()
    currentChanged = Signal()
    currentSourcesChanged = Signal()
    sourceChanged = Signal(str)              # slug: a source has other settings now; ask which to use
    downloadChanged = Signal()
    message = Signal(str)
    problem = Signal(str)                    # something went wrong

    def __init__(self, replay: ReplayApp):
        super().__init__()
        self._app = replay
        self._current: SessionBridge | None = None
        self._download: Download | None = None
        self.currentChanged.connect(self.currentSourcesChanged)

    def _try(self, action: Callable[[], object]) -> str:
        try:
            action()
            return ""
        except EXPECTED as exc:
            return str(exc)

    # ------------------------------------------------------------------ sources

    @Property("QVariantList", notify=pluginsChanged)
    def sourceTypes(self) -> list:
        return [{"id": t.id, "name": t.name, "description": t.description, "origin": t.origin or "",
                 "fields": [f.model_dump() for f in describe(t.Params)],
                 "defaults": t.Params().model_dump(mode="json")} for t in self._app.sources.types.values()]

    @Property("QVariantList", notify=sourcesChanged)
    def sources(self) -> list:
        types = self._app.sources.types
        return [{"id": c.id, "name": c.name, "type": c.type, "origin": self._app.sources.origin(c),
                 "typeName": types[c.type].name if c.type in types else c.type, "params": c.params}
                for c in self._app.sources.configs]

    @Property(str, constant=True)
    def warning(self) -> str:
        return self._app.sources.warning or ""

    @Property("QVariantList", notify=pluginsChanged)
    def plugins(self) -> list:
        """Those that could not be loaded, and the ones from the plugins folder, as `text` and whether it `works`."""
        return [{"text": self._about(p), "works": not p.problem} for p in self._app.sources.plugins
                if p.problem or self._is_users(p)]

    def _is_users(self, p: LoadedPlugin) -> bool:
        return Path(p.where).parent == self._app.plugins_dir

    @staticmethod
    def _about(p: LoadedPlugin) -> str:
        if p.problem:
            state = "has a mistake, so its last working version stays" if p.plugin else "can't be used"
            return f"Plugin {Path(p.where).name} {state}. {p.problem}"
        names = [i.title for i in p.indicators] + [f"{t.name} ({f'{t.origin} source' if t.origin else 'source'})" for t in p.source_types]
        return f"Plugin {p.name} adds {', '.join(names) or 'nothing'}."

    @Slot()
    def reloadPlugins(self) -> None:
        """After a change in the plugins folder. An open session gets its charts again."""
        self._app.reload_plugins()
        self.pluginsChanged.emit()
        self.sourcesChanged.emit()
        if self._current is not None:
            self._current.restartCharts()
        plugins = self._app.sources.plugins
        problems = [self._about(p) for p in plugins if p.problem]
        mine = [self._about(p) for p in plugins if not p.problem and self._is_users(p)]
        (self.problem if problems else self.message).emit(
            "\n".join(problems or mine or ["There are no plugins in the folder."]))

    @Slot(str, result=str)
    def newIndicator(self, title: str) -> str:
        """Make a plugin to start from and open it in the user's editor."""
        def make() -> None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._app.new_indicator(title))))
            self.reloadPlugins()
        return self._try(make)

    @Slot()
    def openPluginsFolder(self) -> None:
        self._app.plugins_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._app.plugins_dir)))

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

    def _names(self, spec: SessionSpec) -> list[dict]:
        """Its sources, those to trade on first, for a NotedLabel."""
        return [{"text": c.name, "note": self._app.sources.origin(c)} for c in self._app.current(spec).configs]

    # ------------------------------------------------------------------ sessions

    @Property("QVariantList", notify=sessionsChanged)
    def sessions(self) -> list:
        out = []
        for s in self._app.sessions.list():
            row = {"slug": s.slug, "name": s.slug, "problem": s.problem or "", "progress": s.progress,
                   "sources": [], "range": "", "clock": "", "symbols": ""}
            if s.spec is not None:
                last = datetime.fromtimestamp(s.spec.end, UTC) - timedelta(seconds=1)
                row |= {"name": s.spec.name, "sources": self._names(s.spec),
                        "range": f"{datetime.fromtimestamp(s.spec.start, UTC):%d %b %Y} to {last:%d %b %Y}",
                        "clock": f"{datetime.fromtimestamp(s.clock / 1000, UTC):%d %b %Y %H:%M} UTC",
                        "symbols": ", ".join(dict.fromkeys(symbol_name(c.symbol) for c in s.spec.charts))}
            out.append(row)
        return out

    @Slot(str, result=str)
    def freeSlug(self, name: str) -> str:
        return self._app.free_slug(name) if name.strip() else ""

    @Slot(str, result="QVariantList")
    def priceSources(self, source_id: str) -> list:
        """The sources that a broker without prices can take them from; [] for any other source."""
        try:
            ids = self._app.price_sources(source_id)
        except EXPECTED:
            return []
        return [s for s in self.sources if s["id"] in ids]

    @Slot(str, "QVariantList", result="QVariantList")
    def matching(self, text: str, symbols: list) -> list:
        """Which of `symbols` look like `text`, the best first."""
        found = [(match(text, s["symbol"], s["description"]), s) for s in symbols] if text.strip() else []
        return [s for rank, s in sorted((f for f in found if f[0] is not None), key=lambda f: f[0])]

    @Slot(str, str, result="QVariantMap")
    def choices(self, source_id: str, prices_id: str) -> dict:
        try:
            return {"problem": "", **self._app.choices(source_id, prices_id)}
        except EXPECTED as exc:
            return {"problem": str(exc), "symbols": [], "currencies": [], "downloads": False}

    @Slot(int, result="QVariantList")
    def timeframes(self, resolution: int) -> list:
        """What bars of that many seconds can show."""
        return [{"value": t, "label": LABELS[t]} for t in timeframes_for(resolution)]

    @Slot(str, str, result="QVariantMap")
    def search(self, text: str, skip: str) -> dict:
        """Symbols of every source but `skip`."""
        return self._app.search(text, skip)

    @Slot(str, str, str, result="QVariantList")
    def missingRates(self, source_id: str, prices_id: str, currency: str) -> list:
        try:
            return self._app.missing_rates(source_id, currency, prices_id)
        except EXPECTED:
            return []

    @Slot(str, result=str)
    def createSession(self, form: str) -> str:
        """Create it and open it."""
        if self._download is not None:
            return BUSY
        made: list[str] = []
        problem = self._try(lambda: made.append(self._app.create(json.loads(form))))
        if made:
            self.sessionsChanged.emit()
            self.openSession(made[0], False)
        return problem

    @Slot(str, result="QVariantMap")
    def picked(self, slug: str) -> dict:
        """The symbols chosen for a session, to change them with changeSymbols."""
        try:
            is_open = self._current is not None and slug == self._current.slug
            spec = self._current.spec if is_open else self._app.to_open(slug)
            return {"problem": "", **self._app.picked(spec)}
        except EXPECTED as exc:
            return {"problem": str(exc), "symbols": [], "trading": "", "downloads": False}

    @Slot(str, "QVariantList", result=str)
    def changeSymbols(self, slug: str, ids: list) -> str:
        """Save and open it."""
        if self._download is not None:
            return BUSY
        if self._current is not None and slug == self._current.slug:
            self.closeSession()                          # its file can be open only once
        if problem := self._try(lambda: self._app.change_symbols(slug, ids)):
            return problem
        self.sessionsChanged.emit()
        self.askToOpen(slug)
        return ""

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
            self.problem.emit(problem)
        self.sessionsChanged.emit()

    # ------------------------------------------------------------------ the open session

    @Slot(str)
    def askToOpen(self, slug: str) -> None:
        """Open it, unless its source changed: then the user chooses first."""
        try:
            problem = self._app.source_problem(slug)
        except EXPECTED as exc:
            self.problem.emit(str(exc))
            return
        if self._download is not None:
            self.problem.emit(BUSY)
            return
        if problem == "changed":
            self.sourceChanged.emit(slug)
            return
        self.openSession(slug, False)
        if problem == "missing" and self._current is not None:
            self.message.emit("A source of this session is no longer in your list. It uses its own copy of the settings.")

    @Slot(str, bool)
    def openSession(self, slug: str, new_settings: bool) -> None:
        """Fetches what its sources lack first; the home screen shows how far that is."""
        if self._download is not None:
            self.problem.emit(BUSY)
            return
        self.closeSession()
        try:
            spec = self._app.to_open(slug, new_settings=new_settings)
        except EXPECTED as exc:
            self.problem.emit(str(exc))
            return
        if not self._app.downloads(spec):
            self._show(slug, new_settings)
            return
        self._download = Download(lambda report: self._app.prepare(spec, report), spec.name, self)
        self._download.changed.connect(self.downloadChanged)
        self._download.finished.connect(lambda: self._downloaded(slug, new_settings))
        self._download.start()
        self.downloadChanged.emit()

    def _downloaded(self, slug: str, new_settings: bool) -> None:
        done, self._download = self._download, None
        self.downloadChanged.emit()
        done.deleteLater()
        if done.cancelled:
            self.message.emit("The download was stopped. What is already here is kept.")
        elif done.failed:
            self.problem.emit(done.failed)
        else:
            self._show(slug, new_settings)
            for problem in done.result:
                self.problem.emit(problem)

    def _show(self, slug: str, new_settings: bool) -> None:
        try:
            session = self._app.open(slug, new_settings=new_settings)
        except EXPECTED as exc:
            self.problem.emit(str(exc))
            return
        self._current = SessionBridge(session, self._app, self)
        self._current.fetchingChanged.connect(self.currentSourcesChanged)
        self.currentChanged.emit()
        if session.warning:
            self.problem.emit(session.warning)

    @Property("QVariantList", notify=currentSourcesChanged)
    def currentSources(self) -> list:
        return self._names(self._current._session.spec) if self._current is not None else []

    @Property("QVariantMap", notify=downloadChanged)
    def download(self) -> dict:
        """{} when nothing is being fetched."""
        d = self._download
        return {} if d is None else {"session": d.title, "text": d.text, "done": d.done, "stopping": d.stopping}

    @Slot()
    def stopDownload(self) -> None:
        if self._download is not None:
            self._download.stop()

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
        if self._download is not None:
            self._download.stop()
        if self._current is not None:
            self._current.player.pause()
            self._current.shut()
