"""Discovering and loading plugins in passes (spec 60). No Qt.

Pass 1  discover: bundled plugins, `fxt_journal.plugins` entry points, the plugins folder.
        Check the API version, disabled list and `requires`. Nothing else of a plugin runs if it fails.
Pass 2  panel types (all plugins), so any strategy may use any plugin's panel types.
Pass 3  strategies; one that needs a missing panel type is disabled with a reason.
Pass 4  front-end parts (QML renderers), read by the front end before its UI loads.

A failure disables only that plugin; its status says why.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import traceback
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from types import ModuleType
from typing import Literal

from ..core import panels as core_panels
from ..core import strategy as core_strategy
from ..sources import api as sources_api
from .api import PLUGIN_API, Plugin, QtRenderer

State = Literal["loaded", "disabled", "unavailable", "error"]


def plugins_dir() -> Path:
    """`<config dir>/plugins`, or `$FXT_JOURNAL_PLUGINS` (tests, portable setups)."""
    import os
    from ..settings import config_dir
    env = os.environ.get("FXT_JOURNAL_PLUGINS")
    return Path(env) if env else config_dir() / "plugins"


@dataclass
class PluginStatus:
    id: str
    name: str
    version: str
    source: Literal["bundled", "package", "folder"]
    location: str
    state: State = "loaded"
    reason: str = ""                         # why it isn't loaded (or what partly failed)
    description: str = ""
    panel_types: list[str] = field(default_factory=list)
    source_types: list[str] = field(default_factory=list)
    strategies: list[str] = field(default_factory=list)
    requires: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


# --------------------------------------------------------------------------- versions

def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4]) or (0,)


def version_ok(version: str, spec: str) -> bool:
    """Minimal specifiers: comma-separated `>=`, `>`, `<=`, `<`, `==`, `!=` (or a bare version = `==`)."""
    have = _version_tuple(version)
    for part in (p.strip() for p in spec.split(",") if p.strip()):
        m = re.match(r"^(>=|<=|==|!=|>|<)?\s*(.+)$", part)
        op, want = (m.group(1) or "=="), _version_tuple(m.group(2))
        n = max(len(have), len(want))
        a, b = have + (0,) * (n - len(have)), want + (0,) * (n - len(want))
        ok = {">=": a >= b, "<=": a <= b, "==": a == b, "!=": a != b, ">": a > b, "<": a < b}[op]
        if not ok:
            return False
    return True


# --------------------------------------------------------------------------- discovery

def _instance(obj) -> Plugin | None:
    if isinstance(obj, Plugin):
        return obj
    if isinstance(obj, type) and issubclass(obj, Plugin) and obj is not Plugin:
        return obj()
    return None


def _import_folder_plugin(path: Path) -> ModuleType:
    """Import `<plugins>/<name>/` (a package) or `<plugins>/<name>.py` under a private name,
    so relative imports inside the plugin work and names can't clash with installed modules."""
    name = "fxt_plugin_" + re.sub(r"\W", "_", path.stem)
    if path.is_dir():
        spec = importlib.util.spec_from_file_location(name, path / "__init__.py",
                                                      submodule_search_locations=[str(path)])
    else:
        spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"can't import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _short_error(exc: BaseException) -> str:
    tb = traceback.extract_tb(exc.__traceback__)
    where = f" ({Path(tb[-1].filename).name}:{tb[-1].lineno})" if tb else ""
    return f"{type(exc).__name__}: {exc}{where}"


class PluginManager:
    def __init__(self, folder: Path | None = None, disabled: set[str] | None = None,
                 bundled: list[Plugin] | None = None, use_entry_points: bool = True):
        self.folder = folder if folder is not None else plugins_dir()
        self.disabled = set(disabled or ())
        self._bundled = bundled
        self._use_entry_points = use_entry_points
        self.plugins: dict[str, Plugin] = {}          # loaded ones
        self.status: dict[str, PluginStatus] = {}
        self.renderers: dict[str, QtRenderer] = {}
        self.strategy_plugin: dict[str, str] = {}     # strategy id -> plugin id
        self.source_type_plugin: dict[str, str] = {}  # data source type id -> plugin id

    # ---- pass 1
    def _candidates(self) -> list[tuple[Plugin | None, str, str, str | None]]:
        """(plugin or None, source, location, error)."""
        out: list[tuple[Plugin | None, str, str, str | None]] = []
        if self._bundled is None:
            from .bundled import BUNDLED
            bundled = [cls() for cls in BUNDLED]
        else:
            bundled = self._bundled
        out += [(p, "bundled", f"fxt_journal ({type(p).__module__})", None) for p in bundled]
        if self._use_entry_points:
            for ep in entry_points(group="fxt_journal.plugins"):
                try:
                    p = _instance(ep.load())
                    out.append((p, "package", ep.value, None if p else "entry point is not a Plugin"))
                except Exception as exc:
                    out.append((None, "package", ep.value, _short_error(exc)))
        if self.folder and self.folder.is_dir():
            for path in sorted(self.folder.iterdir()):
                is_pkg = path.is_dir() and (path / "__init__.py").exists()
                is_mod = path.is_file() and path.suffix == ".py" and not path.name.startswith("_")
                if not (is_pkg or is_mod):
                    continue
                try:
                    module = _import_folder_plugin(path)
                    p = _instance(getattr(module, "plugin", None)) or next(
                        (q for q in (_instance(v) for v in vars(module).values()
                                     if isinstance(v, type) and issubclass(v, Plugin)
                                     and v is not Plugin and v.__module__ == module.__name__) if q), None)
                    out.append((p, "folder", str(path), None if p else "no Plugin found (define `plugin = MyPlugin()`)"))
                except Exception as exc:
                    out.append((None, "folder", str(path), _short_error(exc)))
        return out

    def load(self) -> PluginManager:
        found: dict[str, tuple[Plugin, PluginStatus]] = {}
        for plugin, source, location, error in self._candidates():
            if plugin is None:
                sid = Path(location).stem if source == "folder" else location
                self.status[sid] = PluginStatus(id=sid, name=sid, version="?", source=source, location=location,
                                                state="error", reason=error or "failed to load")
                continue
            st = PluginStatus(id=plugin.id, name=getattr(plugin, "name", plugin.id), version=plugin.version,
                              source=source, location=location, description=plugin.description,
                              requires=dict(plugin.requires))
            if plugin.id in found or plugin.id in self.status:
                st.state, st.reason = "error", f"another plugin already has the id '{plugin.id}'"
                self.status[f"{plugin.id}@{location}"] = st
                continue
            if plugin.api != PLUGIN_API:
                st.state, st.reason = "unavailable", f"built for plugin API {plugin.api}, the app has {PLUGIN_API}"
            elif plugin.id in self.disabled:
                st.state, st.reason = "disabled", "disabled in settings"
            self.status[plugin.id] = st
            found[plugin.id] = (plugin, st)

        # requirements, repeated until stable (a plugin that loses a requirement may break others)
        changed = True
        while changed:
            changed = False
            for pid, (plugin, st) in found.items():
                if st.state != "loaded":
                    continue
                for dep, spec in plugin.requires.items():
                    other = found.get(dep)
                    if other is None or other[1].state != "loaded":
                        why = "not installed" if other is None else other[1].state
                        st.state, st.reason, changed = "unavailable", f"needs plugin '{dep}' {spec} ({why})", True
                        break
                    if not version_ok(other[0].version, spec):
                        st.state, st.reason, changed = "unavailable", \
                            f"needs plugin '{dep}' {spec}, found {other[0].version}", True
                        break
        loaded = [(p, st) for p, st in found.values() if st.state == "loaded"]

        # pass 2: panel types
        for plugin, st in loaded:
            try:
                for ptype in plugin.panel_types():
                    existing = core_panels.PANEL_TYPES.get(ptype.type_id)
                    if existing is not None and existing is not ptype:
                        raise ValueError(f"panel type '{ptype.type_id}' is already provided")
                    core_panels.PANEL_TYPES[ptype.type_id] = ptype
                    st.panel_types.append(ptype.type_id)
            except Exception as exc:
                st.state, st.reason = "error", _short_error(exc)
        # pass 2b: data source types (spec 31)
        for plugin, st in loaded:
            if st.state != "loaded":
                continue
            try:
                for stype in plugin.source_types():
                    if not (isinstance(stype, type) and issubclass(stype, sources_api.SourceType)):
                        raise TypeError(f"{stype!r} is not a SourceType")
                    existing = sources_api.SOURCE_TYPES.get(stype.id)
                    if stype.id == "synthetic" or (existing is not None and existing is not stype):
                        raise ValueError(f"data source type '{stype.id}' is already provided")
                    sources_api.SOURCE_TYPES[stype.id] = stype
                    self.source_type_plugin[stype.id] = plugin.id
                    st.source_types.append(stype.id)
            except Exception as exc:
                st.state, st.reason = "error", _short_error(exc)
        # pass 3: strategies
        for plugin, st in loaded:
            if st.state != "loaded":
                continue
            try:
                for cls in plugin.strategies():
                    missing = [t for t in getattr(cls, "panel_types", ()) if t not in core_panels.PANEL_TYPES]
                    if missing:
                        st.reason = f"strategy '{cls.id}' needs panel types {missing}; it was skipped"
                        continue
                    existing = core_strategy._REGISTRY.get(cls.id)
                    if existing is not None and existing is not cls:
                        st.reason = f"strategy id '{cls.id}' is already used; it was skipped"
                        continue
                    core_strategy.register(cls)
                    self.strategy_plugin[cls.id] = plugin.id
                    for alias in cls.aliases:
                        self.strategy_plugin.setdefault(alias, plugin.id)
                    st.strategies.append(cls.id)
            except Exception as exc:
                st.state, st.reason = "error", _short_error(exc)
        # pass 4: front-end parts
        for plugin, st in loaded:
            if st.state != "loaded":
                continue
            try:
                for type_id, renderer in plugin.qt_renderers().items():
                    self.renderers.setdefault(type_id, renderer)
            except Exception as exc:
                st.reason = f"Qt renderers: {_short_error(exc)}"
        self.plugins = {p.id: p for p, st in loaded if st.state == "loaded"}
        return self

    def statuses(self) -> list[PluginStatus]:
        order = {"bundled": 0, "folder": 1, "package": 2}
        return sorted(self.status.values(), key=lambda s: (order[s.source], s.name.lower()))


_MANAGER: PluginManager | None = None


def load_plugins(folder: Path | None = None, disabled: set[str] | None = None, reload: bool = False) -> PluginManager:
    """The app's plugin manager, loaded once per process (plugins don't reload: restart instead)."""
    global _MANAGER
    if _MANAGER is None or reload:
        _MANAGER = PluginManager(folder=folder, disabled=disabled).load()
    return _MANAGER
