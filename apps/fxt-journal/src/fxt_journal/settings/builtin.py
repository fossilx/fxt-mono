"""The app's own settings sections (spec 60, "Settings"). Keys are dotted paths into AppSettings. No Qt."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from . import AppSettings
from .schema import FieldInfo, SectionInfo

F = FieldInfo

BUILTIN_SECTIONS: list[SectionInfo] = [
    SectionInfo(id="appearance", title="Appearance", fields=[
        F(key="theme_id", title="Theme", kind="choice", choices_from="themes", default="dark",
          description="Colours for the app and its charts. Your own themes go in the user themes folder."),
        F(key="fonts.ui_family", title="UI font", kind="choice", choices_from="ui_fonts", nullable=True,
          null_label="Inter (bundled)", default=None, group="Fonts"),
        F(key="fonts.ui_size", title="UI font size", kind="float", minimum=7, maximum=24, step=0.5,
          decimals=1, unit="pt", default=10.5, group="Fonts"),
        F(key="fonts.mono_family", title="Monospace font", kind="choice", choices_from="mono_fonts",
          nullable=True, null_label="Fira Code (bundled)", default=None, group="Fonts",
          description="Used for notes source, prices and code."),
        F(key="fonts.mono_size", title="Monospace font size", kind="float", minimum=7, maximum=24, step=0.5,
          decimals=1, unit="pt", default=10.5, group="Fonts"),
        F(key="fonts.mono_ligatures", title="Ligatures", kind="bool", default=True, group="Fonts",
          description="Join character pairs such as -> and >= in the monospace font."),
    ]),
    SectionInfo(id="window", title="Window", fields=[
        F(key="native_title_bar", title="Native title bar", kind="bool", default=False, restart=True,
          description="Use the system's title bar and frame instead of the app's own."),
        F(key="window_buttons", title="Window buttons", kind="choice", default="auto",
          disabled_if="native_title_bar", choices_from="window_buttons",
          description="Style of the minimize, maximize and close buttons."),
        F(key="window_effects", title="Window effects", kind="bool", default=True, restart=True,
          disabled_if="native_title_bar",
          description="Rounded corners and shadow. Turn off if the window edge flickers or looks wrong "
                      "with your compositor."),
    ]),
]


def get_path(settings: AppSettings, key: str) -> Any:
    obj: Any = settings.model_dump(mode="json")
    for part in key.split("."):
        obj = obj[part]
    return obj


def set_path(settings: AppSettings, key: str, value: Any) -> AppSettings:
    """A validated copy of `settings` with `key` set; raises ValueError."""
    data = settings.model_dump(mode="json")
    parts = key.split(".")
    node = data
    for part in parts[:-1]:
        node = node[part]
    if parts[-1] not in node:
        raise ValueError(f"unknown setting '{key}'")
    node[parts[-1]] = value
    try:
        return AppSettings.model_validate(data)
    except ValidationError as exc:
        raise ValueError(exc.errors()[0]["msg"]) from None


def builtin_key(key: str) -> bool:
    return any(f.key == key for s in BUILTIN_SECTIONS for f in s.fields)
