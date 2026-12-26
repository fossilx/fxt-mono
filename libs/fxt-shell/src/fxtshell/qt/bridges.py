"""Bridge QObjects the shell exposes to QML: `theme`, `platform`, `app` and `prefs`."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from PySide6.QtCore import Property, QCoreApplication, QObject, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFontDatabase

from .. import platform_profile
from ..app_info import AppInfo
from ..settings import SettingsStore, ShellSettings
from ..settings.builtin import BUILTIN_SECTIONS, default_of, get_path, set_path
from ..settings.schema import SettingsSection, clean_layer, resolve, validate_value
from ..themes import ResolvedTheme, ThemeRegistry, css_color

BUNDLED_UI_FONT = "Inter"
BUNDLED_MONO_FONT = "Fira Code"
WEB_FLAGS = "QTWEBENGINE_CHROMIUM_FLAGS"
WEB_NO_GPU = "--disable-gpu-compositing"


class ThemeBridge(QObject):
    """`theme`: bind to theme.c.<token>, theme.chart.<token>, theme.radius.*, theme.fonts.*"""

    changed = Signal()
    themesChanged = Signal()

    def __init__(self, registry: ThemeRegistry, settings: ShellSettings, families: set[str]):
        super().__init__()
        self._registry = registry
        self._settings = settings
        self._families = families
        self._current: ResolvedTheme = self._safe_resolve(settings.theme_id)
        self._selected_id = self._current.id

    def _safe_resolve(self, theme_id: str) -> ResolvedTheme:
        try:
            return self._registry.resolve(theme_id)
        except Exception:                        # a theme file that broke or went away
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
        return {
            "ui": f.ui_family if f.ui_family in self._families else BUNDLED_UI_FONT,
            "mono": f.mono_family if f.mono_family in self._families else BUNDLED_MONO_FONT,
            "uiSize": f.ui_size, "monoSize": f.mono_size, "ligatures": f.mono_ligatures,
            "uiMissing": bool(f.ui_family and f.ui_family not in self._families),
            "monoMissing": bool(f.mono_family and f.mono_family not in self._families),
        }

    @Property("QVariantList", notify=themesChanged)
    def themes(self) -> list:
        return [t.model_dump() for t in self._registry.list()]

    # ---- actions
    @Slot(str)
    def preview(self, theme_id: str) -> None:
        self._current = self._safe_resolve(theme_id)
        self.changed.emit()

    @Slot()
    def endPreview(self) -> None:
        self.preview(self._selected_id)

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
    def webJson(self) -> str:
        """The theme for a web view: CSS colors as {mode, colors, chart, font, mono}."""
        return json.dumps(self.web_theme())

    def web_theme(self) -> dict[str, Any]:
        t = self._current
        return {
            "id": t.id, "mode": t.mode,
            "colors": {k: css_color(v) for k, v in t.colors.items()},
            "chart": {k: css_color(v) for k, v in t.chart.items()},
            "font": self.fonts["ui"], "mono": self.fonts["mono"],
        }


class PlatformBridge(QObject):
    """`platform`: the only place QML gets platform-dependent decisions from."""

    changed = Signal()

    def __init__(self, settings: ShellSettings):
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


class AppBridge(QObject):
    """`app`: identity, saved window geometry, restart."""

    chromeChanged = Signal()

    def __init__(self, info: AppInfo, store: SettingsStore, settings: ShellSettings, theme_dir: Path):
        super().__init__()
        self._info = info
        self._store = store
        self._settings = settings
        self._theme_dir = theme_dir
        self._startup_chrome = self._chrome()
        self._save_timer = QTimer(self, singleShot=True, interval=400)
        self._save_timer.timeout.connect(self.save)

    def _chrome(self) -> tuple[bool, ...]:
        """The settings that are fixed while the app runs."""
        return self._settings.native_title_bar, self._settings.window_effects, self._settings.web_gpu

    def save(self) -> None:
        self._save_timer.stop()
        self._store.save(self._settings)

    def save_soon(self) -> None:
        self._save_timer.start()

    def flush(self) -> None:
        """Write a pending save now (on quit)."""
        if self._save_timer.isActive():
            self.save()

    @Property(str, constant=True)
    def name(self) -> str:
        return self._info.name

    @Property(str, constant=True)
    def version(self) -> str:
        return self._info.version

    @Property(str, constant=True)
    def about(self) -> str:
        return self._info.about

    @Property(str, constant=True)
    def userThemeDir(self) -> str:
        return str(self._theme_dir)

    @Slot()
    def openThemeDir(self) -> None:
        self._theme_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._theme_dir)))

    @Property(bool, notify=chromeChanged)
    def restartNeeded(self) -> bool:
        return self._chrome() != self._startup_chrome

    @Slot()
    def restart(self) -> None:
        """Save, start a fresh copy of the app with the same command line, then quit."""
        self.save()
        if self._settings.web_gpu:               # the new copy inherits our environment, flag included
            flags = os.environ.get(WEB_FLAGS, "").split()
            os.environ[WEB_FLAGS] = " ".join(f for f in flags if f != WEB_NO_GPU)
        args = list(getattr(sys, "orig_argv", [sys.executable, *sys.argv]))
        if QProcess.startDetached(args[0], args[1:]):
            QCoreApplication.quit()

    @Slot(int, int, int, int, bool)
    def saveGeometry(self, x: int, y: int, width: int, height: int, maximized: bool) -> None:
        w = self._settings.window
        w.maximized = maximized
        if not maximized:                        # keep the size to go back to
            w.x, w.y, w.width, w.height = x, y, width, height
        self.save()


class PrefsBridge(QObject):
    """`prefs`: the settings dialog's model, and the app's own settings for QML to bind to."""

    changed = Signal()
    sectionChanged = Signal(str)                 # id of an app section whose values changed

    def __init__(self, settings: ShellSettings, app: AppBridge, theme: ThemeBridge, platform: PlatformBridge,
                 families: list[str], sections: list[SettingsSection], web_engine: bool = False):
        super().__init__()
        self._settings = settings
        self._app = app
        self._theme = theme
        self._platform = platform
        self._families = families
        self._sections = {s.id: s for s in sections}
        self._hidden = set() if web_engine else {"web_gpu"}
        theme.changed.connect(self.changed)
        theme.changed.connect(app.save_soon)

    # ---- for Python
    def values_of(self, section: str) -> BaseModel:
        """An app section's settings in effect, as its model."""
        return resolve(self._sections[section].model, self._settings.sections.get(section))

    # ---- for QML
    @Property("QVariantMap", notify=changed)
    def values(self) -> dict:
        """{section id: {key: value}} for the app's sections, e.g. `prefs.values.demo.count`."""
        return {sid: self.values_of(sid).model_dump(mode="json") for sid in self._sections}

    @Property("QVariantList", notify=changed)
    def sections(self) -> list:
        out: list[dict] = []
        for section in BUILTIN_SECTIONS:
            section = section.model_copy(update={"fields": [f for f in section.fields if f.key not in self._hidden]})
            d = section.model_dump(mode="json")
            d["values"] = {f.key: get_path(self._settings, f.key) for f in section.fields}
            d["modified"] = [f.key for f in section.fields if d["values"][f.key] != f.default]
            d["problems"] = []
            out.append(d)
        for sid, section in self._sections.items():
            d = section.info().model_dump(mode="json")
            kept, d["problems"] = clean_layer(section.model, self._settings.sections.get(sid, {}))
            d["values"] = section.model.model_validate(kept).model_dump(mode="json")
            d["modified"] = list(kept)
            out.append(d)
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

    @Slot(str, str, "QVariant", result=str)
    def set(self, section: str, key: str, value: Any) -> str:
        """Set a value; returns an error message or ""."""
        try:
            if section in self._sections:
                self._set_app(section, key, value)
            else:
                self._set_builtin(key, value)
        except ValueError as exc:
            return str(exc)
        return ""

    @Slot(str, str)
    def reset(self, section: str, key: str) -> None:
        if section not in self._sections:
            self._set_builtin(key, default_of(key))
            return
        layer = self._settings.sections.get(section, {})
        if key in layer:
            del layer[key]
            if not layer:
                del self._settings.sections[section]
            self._app.save_soon()
            self.changed.emit()
            self.sectionChanged.emit(section)

    def _set_app(self, section: str, key: str, value: Any) -> None:
        model = self._sections[section].model
        kept, _ = clean_layer(model, self._settings.sections.get(section, {}))
        stored = validate_value(model, key, value, kept)
        self._settings.sections.setdefault(section, {})[key] = stored
        self._app.save_soon()
        self.changed.emit()
        self.sectionChanged.emit(section)

    def _set_builtin(self, key: str, value: Any) -> None:
        updated = set_path(self._settings, key, value)          # validates first (raises ValueError)
        # The bridges share this one settings object, so copy the values into it.
        for name in type(self._settings).model_fields:
            setattr(self._settings, name, getattr(updated, name))
        if key == "theme_id":
            self._theme.select(value)
        elif key.startswith("fonts."):
            self._theme.changed.emit()
        elif key == "window_buttons":
            self._platform.refresh()
        self._app.chromeChanged.emit()
        self._app.save_soon()
        self.changed.emit()
