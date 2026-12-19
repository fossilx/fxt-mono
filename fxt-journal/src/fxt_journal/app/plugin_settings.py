"""Plugin and strategy settings: sections, user scope storage, views (spec 60, "Settings"). No Qt.

Built-in app settings (appearance, window, data) are handled by the front end's settings store;
this module covers the sections contributed by plugins and strategies, which the service needs
too (strategy settings drive panels through `Strategy.setting_bindings`).
"""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel

from ..core.strategy import Strategy
from ..settings.schema import FieldInfo, Scope, SectionInfo, clean_layer, describe


class UserSettings(Protocol):
    """User-scope values of plugin/strategy sections (the app stores them in AppSettings)."""
    def get(self, section: str) -> dict[str, Any]: ...
    def put(self, section: str, values: dict[str, Any]) -> None: ...


class MemoryUserSettings:
    def __init__(self, data: dict[str, dict[str, Any]] | None = None):
        self.data = data if data is not None else {}

    def get(self, section: str) -> dict[str, Any]:
        return dict(self.data.get(section, {}))

    def put(self, section: str, values: dict[str, Any]) -> None:
        if values:
            self.data[section] = dict(values)
        else:
            self.data.pop(section, None)


class SettingsSectionView(SectionInfo):
    user: dict[str, Any] = {}                  # keys set at user scope
    session: dict[str, Any] | None = None      # keys overridden in the open session; None = no session scope here
    effective: dict[str, Any] = {}
    sources: dict[str, str] = {}               # key -> "default" | "user" | "session"
    problems: list[str] = []                   # stored values that no longer validate (ignored)


def _doc(model: type[BaseModel]) -> str:
    doc = model.__doc__ or ""
    if doc == BaseModel.__doc__ or not doc.strip():
        return ""
    return " ".join(doc.split())


def strategy_section_id(strategy_id: str) -> str:
    return f"strategy:{strategy_id}"


def collect_sections(strategies: dict[str, type[Strategy]]) -> dict[str, tuple[SectionInfo, type[BaseModel]]]:
    """Sections from loaded plugins (plugin-wide settings) and registered strategies."""
    from ..plugins import load_plugins
    mgr = load_plugins()
    scopes: list[Scope] = ["user", "session"]
    out: dict[str, tuple[SectionInfo, type[BaseModel]]] = {}
    for pid, plugin in mgr.plugins.items():
        model = plugin.settings_model()
        if model is None:
            continue
        sid = f"plugin:{pid}"
        out[sid] = (SectionInfo(id=sid, title=plugin.name, group="plugins", owner=pid, scopes=scopes,
                                description=_doc(model) or plugin.description, fields=describe(model, scopes)), model)
    for cls in {id(c): c for c in strategies.values()}.values():
        if cls.Settings is None:
            continue
        sid = strategy_section_id(cls.id)
        out[sid] = (SectionInfo(id=sid, title=cls.name, group="plugins", owner=mgr.strategy_plugin.get(cls.id, ""),
                                scopes=scopes, description=_doc(cls.Settings),
                                fields=describe(cls.Settings, scopes)), cls.Settings)
    return out


def section_view(info: SectionInfo, model: type[BaseModel], user: dict[str, Any],
                 session: dict[str, Any] | None) -> SettingsSectionView:
    u, problems = clean_layer(model, user)
    s, p2 = clean_layer(model, session or {}, u)
    effective = model.model_validate({**u, **s}).model_dump(mode="json")
    sources = {k: "session" if k in s else "user" if k in u else "default" for k in model.model_fields}
    return SettingsSectionView(**info.model_dump(), user=u, session=None if session is None else s,
                               effective=effective, sources=sources, problems=problems + p2)


__all__ = ["FieldInfo", "MemoryUserSettings", "SettingsSectionView", "UserSettings", "collect_sections",
           "section_view", "strategy_section_id"]
