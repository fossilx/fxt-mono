"""Bridge QObjects exposed to QML. View-models only: no business logic lives here.

Data crosses into QML as JSON strings (parsed with JSON.parse) or QVariantMaps, so the
QML side sees exactly the pydantic models the service returns.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError
import sys

from PySide6.QtCore import Property, QCoreApplication, QObject, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFontDatabase, QGuiApplication

from ..app.service import JournalService, NavigationError
from ..core.data import VisibilityViolation
from ..core.model import OrderMode, Phase, Side
from ..core.strategy import StrategyValidationError
from .. import platform_profile
from ..settings import AppSettings, FontSettings, SettingsStore
from ..themes import ResolvedTheme, ThemeRegistry

BUNDLED_UI_FONT = "Inter"
BUNDLED_MONO_FONT = "Fira Code"


def _css_color(value: str) -> str:
    """Theme colors use Qt's #AARRGGBB; CSS reads 8-digit hex as #RRGGBBAA, so convert to rgba()."""
    if isinstance(value, str) and value.startswith("#") and len(value) == 9:
        a, r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5, 7))
        return f"rgba({r},{g},{b},{a / 255:.3f})"
    return value


def _ok(payload: Any) -> str:
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump(mode="json")
    elif isinstance(payload, list):
        payload = [p.model_dump(mode="json") if hasattr(p, "model_dump") else p for p in payload]
    return json.dumps({"ok": True, "data": payload})


def _err(exc: Exception) -> str:
    issues = [str(i) for i in getattr(exc, "issues", [])]
    if isinstance(exc, ValidationError):
        issues = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
    return json.dumps({"ok": False, "error": str(exc).splitlines()[0] if str(exc) else type(exc).__name__,
                       "issues": issues})


# --------------------------------------------------------------------------- theme

class ThemeBridge(QObject):
    """Exposed as `theme`. Components bind to theme.c.<token>, theme.chart.<token>, theme.fonts.*"""

    changed = Signal()
    themesChanged = Signal()

    def __init__(self, registry: ThemeRegistry, settings: AppSettings, families: set[str]):
        super().__init__()
        self._registry = registry
        self._settings = settings
        self._families = families
        self._current: ResolvedTheme = self._safe_resolve(settings.theme_id)
        self._selected_id = self._current.id

    def _safe_resolve(self, theme_id: str) -> ResolvedTheme:
        try:
            return self._registry.resolve(theme_id)
        except Exception:
            return self._registry.resolve("dark")

    # ---- properties
    @Property("QVariantMap", notify=changed)
    def c(self) -> dict:
        return self._current.colors

    @Property("QVariantMap", notify=changed)
    def chart(self) -> dict:
        return self._current.chart

    @Property("QVariantMap", notify=changed)
    def radius(self) -> dict:
        return self._current.radius

    @Property(str, notify=changed)
    def mode(self) -> str:
        return self._current.mode

    @Property(str, notify=changed)
    def themeId(self) -> str:
        return self._selected_id

    @Property("QVariantMap", notify=changed)
    def fonts(self) -> dict:
        f = self._settings.fonts
        ui = f.ui_family if f.ui_family in self._families else BUNDLED_UI_FONT
        mono = f.mono_family if f.mono_family in self._families else BUNDLED_MONO_FONT
        return {
            "ui": ui, "mono": mono, "uiSize": f.ui_size, "monoSize": f.mono_size,
            "ligatures": f.mono_ligatures,
            "uiMissing": bool(f.ui_family and f.ui_family not in self._families),
            "monoMissing": bool(f.mono_family and f.mono_family not in self._families),
        }

    @Property("QVariantList", notify=themesChanged)
    def themes(self) -> list:
        return [t.model_dump() for t in self._registry.list()]

    @Property("QVariantList", notify=themesChanged)
    def warnings(self) -> list:
        return list(self._registry.warnings)

    # ---- actions
    @Slot(str)
    def preview(self, theme_id: str) -> None:
        self._current = self._safe_resolve(theme_id)
        self.changed.emit()

    @Slot()
    def endPreview(self) -> None:
        self._current = self._safe_resolve(self._selected_id)
        self.changed.emit()

    @Slot(str)
    def select(self, theme_id: str) -> None:
        self._current = self._safe_resolve(theme_id)
        self._selected_id = self._current.id
        self._settings.theme_id = self._selected_id
        self.changed.emit()

    @Slot()
    def reload(self) -> None:
        self._registry.reload()
        self.themesChanged.emit()
        self.endPreview()

    @Slot(result=str)
    def chartThemeJson(self) -> str:
        chart = {k: _css_color(v) for k, v in self._current.chart.items()}
        return json.dumps({**chart, "fontFamily": self.fonts["ui"], "mode": self._current.mode})

    def fonts_changed(self) -> None:
        self.changed.emit()


# --------------------------------------------------------------------------- platform profile

class PlatformBridge(QObject):
    """Exposed as `platform`. The only place QML gets platform-dependent decisions from."""

    changed = Signal()

    def __init__(self, settings: AppSettings):
        super().__init__()
        self._settings = settings
        self._profile = platform_profile.resolve(settings.window_buttons)

    def refresh(self) -> None:
        self._profile = platform_profile.resolve(self._settings.window_buttons)
        self.changed.emit()

    @Property(str, notify=changed)
    def os(self) -> str:
        return self._profile.os

    @Property(str, notify=changed)
    def desktop(self) -> str:
        return self._profile.desktop

    @Property(str, notify=changed)
    def windowButtons(self) -> str:
        return self._profile.window_buttons

    @Property(str, notify=changed)
    def windowButtonsDefault(self) -> str:
        return self._profile.window_buttons_default

    @Property(str, notify=changed)
    def buttonSide(self) -> str:
        return self._profile.button_side

    @Property(str, notify=changed)
    def primaryModifier(self) -> str:
        return self._profile.primary_modifier


# --------------------------------------------------------------------------- app settings

class PluginsBridge(QObject):
    """Exposed as `plugins` (spec 60): renderer lookup for panel types, plugin status, enable/disable."""

    changed = Signal()

    def __init__(self, manager, settings: AppSettings, store: SettingsStore):
        super().__init__()
        self._mgr = manager
        self._settings = settings
        self._store = store
        self._startup_disabled = set(settings.disabled_plugins)

    @Slot(str, result=str)
    def rendererUrl(self, panel_type: str) -> str:
        r = self._mgr.renderers.get(panel_type)
        return QUrl.fromLocalFile(str(r.qml)).toString() if r else ""

    @Property("QVariantList", notify=changed)
    def statuses(self) -> list:
        disabled = set(self._settings.disabled_plugins)
        out = []
        for st in self._mgr.statuses():
            d = st.as_dict()
            d["enabled"] = st.id not in disabled
            out.append(d)
        return out

    @Property(str, constant=True)
    def folder(self) -> str:
        return str(self._mgr.folder)

    @Property(bool, notify=changed)
    def restartNeeded(self) -> bool:
        return set(self._settings.disabled_plugins) != self._startup_disabled

    @Slot(str, bool)
    def setEnabled(self, plugin_id: str, on: bool) -> None:
        disabled = [p for p in self._settings.disabled_plugins if p != plugin_id]
        if not on:
            disabled.append(plugin_id)
        self._settings.disabled_plugins = disabled
        self._store.save(self._settings)
        self.changed.emit()

    @Slot()
    def openFolder(self) -> None:
        self._mgr.folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._mgr.folder)))


class AppBridge(QObject):
    """Exposed as `app`: settings, fonts, window state."""

    settingsChanged = Signal()

    def __init__(self, store: SettingsStore, settings: AppSettings, theme: ThemeBridge,
                 families: list[str], user_theme_dir: Path):
        super().__init__()
        self._store = store
        self._settings = settings
        self._theme = theme
        self._families = families
        self._user_theme_dir = user_theme_dir
        self._save_timer = QTimer(self, singleShot=True, interval=400)
        self._save_timer.timeout.connect(self._save)
        theme.changed.connect(self._save_timer.start)

    def _save(self) -> None:
        self._store.save(self._settings)

    @Property("QVariantMap", notify=settingsChanged)
    def settings(self) -> dict:
        return self._settings.model_dump(mode="json")

    @Property(bool, notify=settingsChanged)
    def nativeTitleBar(self) -> bool:
        return self._settings.native_title_bar

    def set_startup_chrome(self, native_title_bar: bool, window_effects: bool) -> None:
        self._startup_chrome = (native_title_bar, window_effects)

    @Property(bool, notify=settingsChanged)
    def restartNeeded(self) -> bool:
        current = (self._settings.native_title_bar, self._settings.window_effects)
        return current != getattr(self, "_startup_chrome", current)

    @Slot()
    def restart(self) -> None:
        """Save, start a fresh copy of the app with the same command line, then quit."""
        self._save()
        args = list(getattr(sys, "orig_argv", [sys.executable, *sys.argv]))
        if QProcess.startDetached(args[0], args[1:]):
            QCoreApplication.quit()

    def set_platform(self, platform: "PlatformBridge") -> None:
        self._platform = platform

    @Property(str, notify=settingsChanged)
    def windowButtons(self) -> str:
        return self._settings.window_buttons

    @Slot(str)
    def setWindowButtons(self, value: str) -> None:
        if value not in ("auto", *platform_profile.WINDOW_BUTTON_STYLES):
            return
        self._settings.window_buttons = value       # type: ignore[assignment]
        self._platform.refresh()
        self.settingsChanged.emit()
        self._save_timer.start()

    @Property(bool, notify=settingsChanged)
    def windowEffects(self) -> bool:
        return self._settings.window_effects

    @Slot(bool)
    def setWindowEffects(self, value: bool) -> None:
        self._settings.window_effects = value
        self.settingsChanged.emit()
        self._save_timer.start()

    @Property("QVariantList", constant=True)
    def fontFamilies(self) -> list:
        return self._families

    @Property("QVariantList", constant=True)
    def monoFamilies(self) -> list:
        return [f for f in self._families if QFontDatabase.isFixedPitch(f)]

    @Property(str, constant=True)
    def userThemeDir(self) -> str:
        return str(self._user_theme_dir)

    @Property(str, constant=True)
    def version(self) -> str:
        from .. import __version__
        return __version__

    @Slot(str, "QVariant")
    def setFont(self, key: str, value: Any) -> None:
        data = self._settings.fonts.model_dump()
        data[key] = value if value != "" else None
        try:
            self._settings.fonts = FontSettings.model_validate(data)
        except ValidationError:
            return
        self._theme.fonts_changed()
        self.settingsChanged.emit()
        self._save_timer.start()

    @Slot()
    def resetFonts(self) -> None:
        self._settings.fonts = FontSettings()
        self._theme.fonts_changed()
        self.settingsChanged.emit()
        self._save_timer.start()

    @Slot(bool)
    def setNativeTitleBar(self, value: bool) -> None:
        self._settings.native_title_bar = value
        self.settingsChanged.emit()
        self._save_timer.start()

    @Slot(int, int, int, int, bool)
    def saveGeometry(self, x: int, y: int, w: int, h: int, maximized: bool) -> None:
        g = self._settings.window
        g.maximized = maximized
        if not maximized:
            g.x, g.y, g.width, g.height = x, y, w, h
        self._save()


# --------------------------------------------------------------------------- session

class SessionBridge(QObject):
    """Exposed as `session`: thin JSON wrapper over JournalService for the open session."""

    sessionChanged = Signal()
    sessionsChanged = Signal()
    saved = Signal()                # something was written to the session file
    tagsChanged = Signal()
    bookmarksChanged = Signal()
    dataChanged = Signal()          # the open session's bars may differ now: panels reload (spec 31)

    def __init__(self, service: JournalService):
        super().__init__()
        self._svc = service
        self._sid: str | None = None
        self._last_saved = ""

    @Property(bool, notify=sessionChanged)
    def isOpen(self) -> bool:
        return self._sid is not None

    @Property(str, notify=sessionChanged)
    def infoJson(self) -> str:
        return self._svc.session_info(self._sid).model_dump_json() if self._sid else "{}"

    @Property(str, notify=saved)
    def lastSaved(self) -> str:
        return self._last_saved

    @Property(str, constant=True)
    def folder(self) -> str:
        return str(getattr(self._svc.store, "folder", ""))

    def _mark_saved(self) -> None:
        from datetime import datetime
        self._last_saved = datetime.now().strftime("%H:%M:%S")
        self.saved.emit()

    # ----------------------------------------------------------- sessions

    @Slot(result=str)
    def strategies(self) -> str:
        return _ok(self._svc.list_strategies())

    @Slot(result=str)
    def sessions(self) -> str:
        return _ok(self._svc.list_sessions())

    @Slot(str, str, str, str, str, result=str)
    def create(self, name: str, strategy_id: str, params_json: str, order_mode: str, seed: str) -> str:
        try:
            info = self._svc.create_session(
                name, strategy_id, json.loads(params_json), OrderMode(order_mode),
                int(seed) if seed.strip() else None)
        except (StrategyValidationError, ValidationError, ValueError, KeyError) as exc:
            return _err(exc)
        self._switch_to(info.id)
        self.sessionsChanged.emit()
        return _ok(info)

    @Slot(str, str, str, str, str, str, result=str)
    def createWithSlug(self, name: str, strategy_id: str, params_json: str, order_mode: str, seed: str,
                       slug: str) -> str:
        return self.createSession(name, strategy_id, params_json, order_mode, seed, slug, "")

    @Slot(str, str, str, str, str, str, str, result=str)
    def createSession(self, name: str, strategy_id: str, params_json: str, order_mode: str, seed: str,
                      slug: str, source: str) -> str:
        try:
            info = self._svc.create_session(
                name, strategy_id, json.loads(params_json), OrderMode(order_mode),
                int(seed) if seed.strip() else None, slug.strip() or None, source.strip() or None)
            if source.strip():
                self._svc.set_default_source(source.strip())      # preselected next time (spec 31)
        except (StrategyValidationError, ValidationError, ValueError, KeyError) as exc:
            return _err(exc)
        self._switch_to(info.id)
        self.sessionsChanged.emit()
        return _ok(info)

    @Slot(str, result=str)
    def setSource(self, slug: str) -> str:
        """Point the open session at a data source instance (spec 31)."""
        out = self._call(self._svc.set_session_source, slug, saves=True)
        self.sessionChanged.emit()
        self.dataChanged.emit()
        return out

    # ---- slugs and addresses (spec 07)
    def current_slug(self) -> str:
        s = self._svc.open.get(self._sid) if self._sid else None
        return s.slug if s else ""

    @Slot(str, str, result=str)
    def slugProblem(self, slug: str, ref: str) -> str:
        try:
            return self._svc.slug_problem(slug, ref or None)
        except (KeyError, ValueError, OSError) as exc:
            return str(exc)

    @Slot(str, result=str)
    def suggestSlug(self, name: str) -> str:
        return self._svc.unique_slug(name)

    @Slot(str, str, result=str)
    def setSlug(self, ref: str, slug: str) -> str:
        out = self._ref_call(self._svc.set_slug, ref, slug)
        self.sessionsChanged.emit()
        self.sessionChanged.emit()
        return out

    @Slot(str, str, str, result=str)
    def resolveAddress(self, text: str, context_period: str, mode: str) -> str:
        return self._call(self._svc.resolve_address, text, context_period or None, mode or "nav")

    @Slot(str, result=str)
    def addressCompletions(self, text: str) -> str:
        return self._call(self._svc.address_completions, text)

    @Slot(str, str, str, str, result=str)
    def markerLink(self, period_id: str, row_id: str, side: str, name: str) -> str:
        return self._call(self._svc.marker_link, period_id, row_id, Side(side), name)

    @Slot(str, str, result=str)
    def addBookmark(self, address: str, label: str) -> str:
        out = self._call(self._svc.add_bookmark, address, label, saves=True)
        self.bookmarksChanged.emit()
        return out

    @Slot(int, str, result=str)
    def updateBookmark(self, bookmark_id: int, label: str) -> str:
        out = self._call(self._svc.update_bookmark, bookmark_id, label, saves=True)
        self.bookmarksChanged.emit()
        return out

    @Slot(int, result=str)
    def deleteBookmark(self, bookmark_id: int) -> str:
        out = self._call(self._svc.delete_bookmark, bookmark_id, saves=True)
        self.bookmarksChanged.emit()
        return out

    def _switch_to(self, sid: str | None) -> None:
        if self._sid and self._sid != sid:
            self._svc.close_session(self._sid)
        self._sid = sid
        self.sessionChanged.emit()
        self.tagsChanged.emit()
        self.bookmarksChanged.emit()

    @Slot(str, result=str)
    def open(self, ref: str) -> str:
        try:
            info = self._svc.open_session(ref)
        except Exception as exc:                       # broken file, missing strategy, newer schema …
            return _err(exc)
        self._switch_to(info.id)
        return _ok(info)

    @Slot()
    def close(self) -> None:
        self._switch_to(None)
        self.sessionsChanged.emit()

    def _ref_call(self, fn, *args) -> str:
        try:
            out = _ok(fn(*args))
        except Exception as exc:
            return _err(exc)
        self.sessionsChanged.emit()
        if self._sid:
            self.sessionChanged.emit()
        return out

    @Slot(str, str, result=str)
    def rename(self, ref: str, name: str) -> str:
        return self._ref_call(self._svc.rename_session, ref, name)

    @Slot(str, result=str)
    def duplicate(self, ref: str) -> str:
        return self._ref_call(self._svc.duplicate_session, ref)

    @Slot(str, result=str)
    def remove(self, ref: str) -> str:
        if self._sid and self._svc.open.get(self._sid) and ref in (self._sid, str(self._svc.open[self._sid].path)):
            self._sid = None
            self.sessionChanged.emit()
        return self._ref_call(self._svc.delete_session, ref)

    # ----------------------------------------------------------- open session

    def _call(self, fn, *args, saves: bool = False) -> str:
        if not self._sid:
            return json.dumps({"ok": False, "error": "no session open", "issues": []})
        try:
            out = _ok(fn(self._sid, *args))
        except (NavigationError, VisibilityViolation, KeyError, ValidationError, ValueError, OSError) as exc:
            return _err(exc)
        if saves:
            self._mark_saved()
        return out

    @Slot(result=str)
    def periods(self) -> str:
        return self._call(self._svc.periods)

    @Slot(str, result=str)
    def loadPeriod(self, period_id: str) -> str:
        return self._call(self._svc.load_period, period_id)

    @Slot(str, str, result=str)
    def linkTargets(self, query: str, context_period: str) -> str:
        return self._call(self._svc.link_targets, query, context_period)

    @Slot(str, str, result=str)
    def linkTargetParts(self, period_id: str, context_period: str) -> str:
        return self._call(self._svc.link_target_parts, period_id, context_period)

    @Slot(str, str, result=str)
    def copyLink(self, period_id: str, target: str) -> str:
        """Put a period/page/row link on the clipboard; returns the Markdown."""
        out = self._call(self._svc.copy_link, period_id, target)
        r = json.loads(out)
        if r.get("ok"):
            QGuiApplication.clipboard().setText(r["data"])
        return out

    @Slot(str, str, str, str, result=str)
    def pinLink(self, period_id: str, row_id: str, side: str, args_json: str) -> str:
        """args: {x, x2?, y?, note_period?} (x in UTC seconds)."""
        a = json.loads(args_json)
        return self._call(self._svc.pin_link, period_id, row_id, Side(side), float(a["x"]),
                          float(a["x2"]) if a.get("x2") is not None else None, a.get("y"),
                          a.get("note_period", ""))

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot(str, result=str)
    def backlinks(self, period_id: str) -> str:
        return self._call(self._svc.backlinks, period_id)

    @Slot(str, str, str, result=str)
    def table(self, period_id: str, side: str, row_id: str) -> str:
        return self._call(self._svc.table, period_id, Side(side), row_id)

    @Slot(str, str, result=str)
    def setPage(self, period_id: str, page_id: str) -> str:
        return self._call(self._svc.set_page, period_id, page_id)

    @Slot(str, str, result=str)
    def setUi(self, key: str, value_json: str) -> str:
        return self._call(self._svc.set_ui, key, json.loads(value_json))

    @Slot(str, str, str, result=str)
    def importedDrawings(self, period_id: str, row_id: str, side: str) -> str:
        return self._call(self._svc.imported_drawings, period_id, row_id, Side(side))

    @Slot(str, str, str, result=str)
    def boundSettings(self, period_id: str, row_id: str, side: str) -> str:
        return self._call(self._svc.bound_settings, period_id, row_id, Side(side))

    @Slot(str, str, result=str)
    def rowView(self, period_id: str, row_id: str) -> str:
        return self._call(self._svc.row_view, period_id, row_id)

    @Slot(str, result=str)
    def reveal(self, period_id: str) -> str:
        out = self._call(self._svc.reveal, period_id, saves=True)
        self.sessionChanged.emit()
        return out

    @Slot(result=str)
    def nextPeriod(self) -> str:
        out = self._call(self._svc.next_period, saves=True)
        self.sessionChanged.emit()
        return out

    @Slot(str, str, str, result=str)
    def bars(self, period_id: str, side: str, row_id: str) -> str:
        return self._call(self._svc.bars, period_id, Side(side), row_id)

    @Slot(str, str, str, str, result=str)
    def savePanelState(self, period_id: str, row_id: str, side: str, state_json: str) -> str:
        return self._call(self._svc.save_panel_state, period_id, row_id, Side(side), json.loads(state_json), saves=True)

    @Slot(str, str, str, result=str)
    def setInput(self, period_id: str, key: str, value: str) -> str:
        """A row call (spec 21); "" clears it."""
        return self._call(self._svc.set_input, period_id, key, value or None, saves=True)

    @Slot(result=str)
    def sessionLog(self) -> str:
        return self._call(self._svc.session_log)

    @Slot(str, str, str)
    def savePanelSettings(self, row_id: str, side: str, settings_json: str) -> None:
        self._call(self._svc.save_panel_settings, row_id, Side(side), json.loads(settings_json), saves=True)

    @Slot(str, str)
    def saveRowLayout(self, row_id: str, layout_json: str) -> None:
        self._call(self._svc.save_row_layout, row_id, json.loads(layout_json), saves=True)

    @Slot(str, str, str, str, result=str)
    def saveNote(self, period_id: str, row_id: str, phase: str, text: str) -> str:
        out = self._call(self._svc.save_note, period_id or None, row_id or None,
                         Phase(phase) if phase else None, text, saves=True)
        self.tagsChanged.emit()
        return out

    def link_index(self) -> dict:
        try:
            return self._svc.link_index(self._sid) if self._sid else {}
        except KeyError:
            return {}

    @Slot(str, result=str)
    def notesWithTag(self, tag: str) -> str:
        return self._call(self._svc.notes_with_tag, tag)

    @Slot(result=str)
    def sessionNotes(self) -> str:
        return self._svc.session_notes(self._sid) if self._sid else ""

    @Slot(result=str)
    def tags(self) -> str:
        return self._call(self._svc.tags)

    @Slot(result=str)
    def bookmarks(self) -> str:
        return self._call(self._svc.bookmarks)

    @Slot(str, bool, str, result=str)
    def setBookmark(self, period_id: str, on: bool, label: str) -> str:
        out = self._call(self._svc.set_bookmark, period_id, on, label, saves=True)
        self.bookmarksChanged.emit()
        self.sessionChanged.emit()
        return out
