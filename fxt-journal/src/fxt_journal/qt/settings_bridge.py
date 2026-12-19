"""`prefs`: the settings dialog's model (spec 60, "Settings").

Merges the app's built-in sections (AppSettings, applied through the existing bridges so their
side effects still happen) with plugin and strategy sections from the service.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QFontDatabase

from ..app.service import JournalService
from ..settings import AppSettings, SettingsStore
from ..settings.builtin import BUILTIN_SECTIONS, get_path, set_path


class AppUserSettings:
    """User scope of plugin/strategy sections, kept in AppSettings.plugin_settings (saved on change)."""

    def __init__(self, settings: AppSettings, store: SettingsStore):
        self._settings = settings
        self._store = store

    def get(self, section: str) -> dict[str, Any]:
        return dict(self._settings.plugin_settings.get(section, {}))

    def put(self, section: str, values: dict[str, Any]) -> None:
        if values:
            self._settings.plugin_settings[section] = dict(values)
        else:
            self._settings.plugin_settings.pop(section, None)
        self._store.save(self._settings)


class SettingsBridge(QObject):
    changed = Signal()
    # A strategy setting changed: panels re-read their bound values (session.boundSettings).
    boundChanged = Signal()

    def __init__(self, settings: AppSettings, store: SettingsStore, app_bridge, theme, platform, session,
                 service: JournalService, families: list[str]):
        super().__init__()
        self._settings = settings
        self._store = store
        self._app = app_bridge
        self._theme = theme
        self._platform = platform
        self._session = session
        self._svc = service
        self._families = families
        # coalesce bursts (theme preview, several settings signals at once)
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self.changed)
        for sig in (app_bridge.settingsChanged, theme.changed, session.sessionChanged):
            sig.connect(self._timer.start)

    # ------------------------------------------------------------------ model

    def _sid(self) -> str | None:
        return getattr(self._session, "_sid", None)

    @Property(bool, notify=changed)
    def hasSession(self) -> bool:
        return bool(self._sid())

    @Property("QVariantList", notify=changed)
    def sections(self) -> list:
        out: list[dict] = []
        for section in BUILTIN_SECTIONS:
            d = section.model_dump(mode="json")
            effective = {f.key: get_path(self._settings, f.key) for f in section.fields}
            d["effective"] = effective
            d["user"] = {k: v for k, v in effective.items()
                         if v != next(f.default for f in section.fields if f.key == k)}
            d["session"] = None
            d["sources"] = {k: "user" if k in d["user"] else "default" for k in effective}
            d["problems"] = []
            out.append(d)
        for view in self._svc.settings_sections(self._sid()):
            out.append(view.model_dump(mode="json"))
        return out

    @Slot(str, result="QVariantList")
    def choices(self, name: str) -> list:
        if name == "themes":
            return [{"value": t["id"], "label": t["name"]} for t in self._theme.themes]
        if name == "ui_fonts":
            return [{"value": f, "label": f} for f in self._families]
        if name == "mono_fonts":
            return [{"value": f, "label": f} for f in self._families if QFontDatabase.isFixedPitch(f)]
        if name == "window_buttons":
            names = {"windows": "Windows", "chevrons": "Chevrons", "mac": "macOS"}
            auto = names.get(self._platform.windowButtonsDefault, "")
            return [{"value": "auto", "label": f"Automatic ({auto})"}] + [
                {"value": k, "label": v} for k, v in names.items()]
        return []

    # ------------------------------------------------------------------ changes

    @Slot(str, str, "QVariant", str, result=str)
    def set(self, section: str, key: str, value: Any, scope: str) -> str:
        """Set a value; returns an error message or ""."""
        try:
            if section.startswith(("plugin:", "strategy:")):
                self._svc.set_setting(section, key, value, scope, self._sid())   # type: ignore[arg-type]
                self.boundChanged.emit()
                if section.startswith("strategy:") and self._svc.pages_changed:
                    self._session.dataChanged.emit()      # pages changed (ranges, spec 21): reload
            else:
                self._set_builtin(key, value)
        except (ValueError, KeyError) as exc:
            return str(exc).strip("'\"")
        self._timer.start()
        return ""

    @Slot(str, str, str)
    def reset(self, section: str, key: str, scope: str) -> None:
        if section.startswith(("plugin:", "strategy:")):
            try:
                self._svc.reset_setting(section, key, scope, self._sid())   # type: ignore[arg-type]
            except (ValueError, KeyError):
                return
            self.boundChanged.emit()
            if section.startswith("strategy:") and self._svc.pages_changed:
                self._session.dataChanged.emit()
        else:
            for s in BUILTIN_SECTIONS:
                for f in s.fields:
                    if f.key == key:
                        self._set_builtin(key, f.default)
        self._timer.start()

    def _set_builtin(self, key: str, value: Any) -> None:
        set_path(self._settings, key, value)              # validate first (raises ValueError)
        if key == "theme_id":
            self._theme.select(value)
        elif key.startswith("fonts."):
            self._app.setFont(key.split(".", 1)[1], value if value is not None else "")
        elif key == "window_buttons":
            self._app.setWindowButtons(value)
        elif key == "window_effects":
            self._app.setWindowEffects(bool(value))
        elif key == "native_title_bar":
            self._app.setNativeTitleBar(bool(value))
        else:
            updated = set_path(self._settings, key, value)
            for name in type(self._settings).model_fields:
                setattr(self._settings, name, getattr(updated, name))
            self._store.save(self._settings)
