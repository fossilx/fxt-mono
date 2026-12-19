"""App settings: a JSON file in the platform config directory (spec 40). No Qt."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from platformdirs import user_config_path, user_data_path
from pydantic import BaseModel, Field, ValidationError

from ..sources.api import SourceInstance

APP_NAME = "fxt-journal"


def config_dir() -> Path:
    return user_config_path(APP_NAME, appauthor=False)


def data_dir() -> Path:
    return user_data_path(APP_NAME, appauthor=False)


class FontSettings(BaseModel):
    ui_family: str | None = None          # None = bundled Inter
    ui_size: float = Field(10.5, ge=7, le=24)
    mono_family: str | None = None        # None = bundled Fira Code
    mono_size: float = Field(10.5, ge=7, le=24)
    mono_ligatures: bool = True


class WindowGeometry(BaseModel):
    x: int | None = None
    y: int | None = None
    width: int = 1400
    height: int = 900
    maximized: bool = False


class AppSettings(BaseModel):
    theme_id: str = "dark"
    fonts: FontSettings = Field(default_factory=FontSettings)
    native_title_bar: bool = False
    window_effects: bool = True          # rounded corners + shadow on the frameless window
    window_buttons: Literal["auto", "windows", "chevrons", "mac"] = "auto"
    # data source instances the user created (spec 31); secrets are kept elsewhere (keychain)
    data_sources: list[SourceInstance] = []
    default_source: str = "synthetic"     # preselected for new sessions (the last one used)
    disabled_plugins: list[str] = []      # plugin ids (spec 60); applies after a restart
    # user-scope values of plugin and strategy settings, by section id ("strategy:<id>", "plugin:<id>");
    # sparse: only keys the user set. Checked against the section's model when read (spec 60).
    plugin_settings: dict[str, dict[str, Any]] = {}
    recent_icons: list[str] = []          # marker icon picker (spec 07), most recent first
    window: WindowGeometry = Field(default_factory=WindowGeometry)


class SettingsStore:
    def __init__(self, path: Path | None = None):
        self.path = path or config_dir() / "settings.json"
        self.warning: str | None = None

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            return AppSettings.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (ValidationError, json.JSONDecodeError, OSError) as exc:
            self.warning = f"settings file ignored: {exc}"
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(settings.model_dump_json(indent=4), encoding="utf-8")
        tmp.replace(self.path)
