"""Theme files: design tokens with `extends` and `@token` references. No Qt."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

SECTIONS = ("colors", "chart", "radius", "spacing")


class ThemeFile(BaseModel):
    id: str
    name: str
    extends: str | None = None
    mode: Literal["dark", "light"] | None = None
    colors: dict[str, str] = Field(default_factory=dict)
    chart: dict[str, str] = Field(default_factory=dict)
    radius: dict[str, float] = Field(default_factory=dict)
    spacing: dict[str, float] = Field(default_factory=dict)


class ThemeInfo(BaseModel):
    id: str
    name: str
    mode: Literal["dark", "light"]
    builtin: bool
    swatch: list[str]                 # bg, surface, accent, positive, negative


class ResolvedTheme(BaseModel):
    id: str
    name: str
    mode: Literal["dark", "light"]
    colors: dict[str, str]
    chart: dict[str, str]
    radius: dict[str, float]
    spacing: dict[str, float]


class ThemeError(ValueError):
    pass


class ThemeRegistry:
    def __init__(self, user_dir: Path | None = None):
        self.user_dir = user_dir
        self.files: dict[str, ThemeFile] = {}
        self.builtin_ids: set[str] = set()
        self.warnings: list[str] = []
        self.reload()

    def reload(self) -> None:
        self.files.clear()
        self.warnings.clear()
        pkg = resources.files(__package__) / "builtin"
        for entry in sorted(pkg.iterdir(), key=lambda e: e.name):
            if entry.name.endswith(".json"):
                tf = ThemeFile.model_validate_json(entry.read_text(encoding="utf-8"))
                self.files[tf.id] = tf
                self.builtin_ids.add(tf.id)
        if self.user_dir and self.user_dir.is_dir():
            for path in sorted(self.user_dir.glob("*.json")):
                added: str | None = None
                try:
                    tf = ThemeFile.model_validate_json(path.read_text(encoding="utf-8"))
                    if tf.id in self.builtin_ids:
                        raise ThemeError(f"id '{tf.id}' is reserved by a built-in theme")
                    added = tf.id
                    self.files[tf.id] = tf
                    self.resolve(tf.id)          # surface broken refs now, not at switch time
                except Exception as exc:         # invalid user themes are skipped, never fatal
                    if added:
                        self.files.pop(added, None)
                    self.warnings.append(f"{path.name}: {exc}")

    def list(self) -> list[ThemeInfo]:
        out = []
        for tid in self.files:
            try:
                r = self.resolve(tid)
            except ThemeError:
                continue
            c = r.colors
            out.append(ThemeInfo(
                id=r.id, name=r.name, mode=r.mode, builtin=tid in self.builtin_ids,
                swatch=[c["bg"], c["surface"], c["accent"], c["positive"], c["negative"]],
            ))
        return sorted(out, key=lambda t: (t.mode != "dark", not t.builtin, t.name.lower()))

    def resolve(self, theme_id: str) -> ResolvedTheme:
        chain: list[ThemeFile] = []
        tid: str | None = theme_id
        while tid:
            if tid not in self.files:
                raise ThemeError(f"unknown theme '{tid}'")
            tf = self.files[tid]
            if tf in chain:
                raise ThemeError(f"circular 'extends' at '{tid}'")
            chain.append(tf)
            tid = tf.extends
        merged: dict[str, dict[str, Any]] = {s: {} for s in SECTIONS}
        mode = "dark"
        for tf in reversed(chain):               # base first, overrides last
            for s in SECTIONS:
                merged[s].update(getattr(tf, s))
            mode = tf.mode or mode
        for s in ("colors", "chart"):
            merged[s] = {k: self._deref(v, merged, s, set()) for k, v in merged[s].items()}
        missing = [k for k in ("bg", "surface", "accent", "positive", "negative", "text")
                   if k not in merged["colors"]]
        if missing:
            raise ThemeError(f"theme '{theme_id}' is missing colors: {', '.join(missing)}")
        return ResolvedTheme(id=theme_id, name=chain[0].name, mode=mode, **merged)

    def _deref(self, value: Any, merged: dict, section: str, seen: set[str]) -> Any:
        if not (isinstance(value, str) and value.startswith("@")):
            return value
        ref = value[1:]
        if ref in seen:
            raise ThemeError(f"circular token reference '@{ref}'")
        seen.add(ref)
        for s in (section, "colors"):
            if ref in merged[s]:
                return self._deref(merged[s][ref], merged, s, seen)
        raise ThemeError(f"unknown token reference '@{ref}'")


def css_color(value: str) -> str:
    """Theme colors use Qt's #AARRGGBB; CSS reads 8-digit hex as #RRGGBBAA, so convert to rgba()."""
    if isinstance(value, str) and value.startswith("#") and len(value) == 9:
        a, r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5, 7))
        return f"rgba({r},{g},{b},{a / 255:.3f})"
    return value
