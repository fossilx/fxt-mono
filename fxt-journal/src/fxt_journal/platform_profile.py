"""Platform profile: the single place that decides platform-dependent behavior (no Qt).

Components ask the profile; they never test the OS themselves (see CLAUDE.md, "Platform-specific
variation"). Inputs: OS, Linux desktop environment, and the user's settings.
"""

from __future__ import annotations

import os
import sys
from typing import Literal

from pydantic import BaseModel

OsName = Literal["linux", "windows", "macos", "other"]
WindowButtonStyle = Literal["windows", "chevrons", "mac"]
WINDOW_BUTTON_STYLES: tuple[WindowButtonStyle, ...] = ("windows", "chevrons", "mac")


class PlatformProfile(BaseModel):
    os: OsName
    desktop: str                         # e.g. "kde", "gnome", "" when unknown / not Linux
    window_buttons: WindowButtonStyle
    window_buttons_default: WindowButtonStyle
    button_side: Literal["left", "right"]
    primary_modifier: Literal["Ctrl", "Cmd"]


def detect_os(platform: str | None = None) -> OsName:
    p = platform or sys.platform
    if p.startswith("linux"):
        return "linux"
    if p.startswith("win"):
        return "windows"
    if p == "darwin":
        return "macos"
    return "other"


def detect_desktop(env: dict[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    raw = env.get("XDG_CURRENT_DESKTOP") or env.get("DESKTOP_SESSION") or ""
    return raw.split(":")[0].strip().lower()


def default_window_buttons(os_name: OsName, desktop: str = "") -> WindowButtonStyle:
    if os_name == "macos":
        return "mac"
    if os_name == "linux":
        return "chevrons"                # Firefox/Zen-style round chevron buttons
    return "windows"


def resolve(setting: str = "auto", platform: str | None = None,
            env: dict[str, str] | None = None) -> PlatformProfile:
    os_name = detect_os(platform)
    desktop = detect_desktop(env) if os_name == "linux" else ""
    default = default_window_buttons(os_name, desktop)
    style: WindowButtonStyle = setting if setting in WINDOW_BUTTON_STYLES else default  # type: ignore[assignment]
    return PlatformProfile(
        os=os_name,
        desktop=desktop,
        window_buttons=style,
        window_buttons_default=default,
        button_side="left" if style == "mac" else "right",
        primary_modifier="Cmd" if os_name == "macos" else "Ctrl",
    )
