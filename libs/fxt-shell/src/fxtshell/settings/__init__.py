"""Shell settings: one JSON file per app, in the platform's config directory. No Qt."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError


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


class ShellSettings(BaseModel):
    theme_id: str = "dark"
    fonts: FontSettings = Field(default_factory=FontSettings)
    native_title_bar: bool = False
    window_effects: bool = True          # rounded corners + shadow on the frameless window
    web_gpu: bool = False                # let web views hand their frames over on the graphics card
    window_buttons: Literal["auto", "windows", "chevrons", "mac"] = "auto"
    console_open: bool = False           # the panel with messages above the status bar
    console_height: int = Field(180, ge=80, le=1000)
    window: WindowGeometry = Field(default_factory=WindowGeometry)
    # The app's own settings by section id. Sparse: only keys the user changed.
    sections: dict[str, dict[str, Any]] = Field(default_factory=dict)


class SettingsStore:
    def __init__(self, path: Path):
        self.path = path
        self.warning: str | None = None

    def load(self) -> ShellSettings | None:
        """The saved settings, or None when there are none (first run, or an unreadable file)."""
        if not self.path.exists():
            return None
        try:
            return ShellSettings.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (ValidationError, json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
            # Keep the broken file: the next save would otherwise overwrite it.
            backup = self.path.with_suffix(".broken.json")
            try:
                self.path.replace(backup)
                kept = f" (kept as {backup.name})"
            except OSError:
                kept = ""
            self.warning = f"Settings file ignored{kept}: {str(exc).splitlines()[0]}"
            return None

    def save(self, settings: ShellSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(settings.model_dump_json(indent=4), encoding="utf-8")
        tmp.replace(self.path)
