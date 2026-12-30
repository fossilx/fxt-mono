"""Plugins: Python files that add sources (later perhaps more). No Qt.

A plugin is a file `<name>.py`, or a folder `<name>` with an `__init__.py`, in the plugins folder:

    from fxtreplay.plugins import Plugin

    class MyPlugin(Plugin):
        id = "my-plugin"
        name = "My plugin"

        def source_types(self):
            return [MySourceType()]          # see fxtreplay/sources/base.py and download.py

    plugin = MyPlugin()

The app's own sources are loaded the same way. A plugin that fails is left out, with the reason.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .sources.base import SourceType

API = 1                               # raised when plugins written for an older version would break
BUILT_IN = ("fxtreplay.sources.lake", "fxtreplay.sources.synthetic", "fxtreplay.sources.dukascopy")


class Plugin:
    id: str
    name: str
    version: str = ""
    api: int = API

    def source_types(self) -> list[SourceType]:
        return []


@dataclass(frozen=True, slots=True)
class LoadedPlugin:
    where: str                        # its file, or the module of one that comes with the app
    plugin: Plugin | None = None
    problem: str | None = None        # why it can't be used

    @property
    def name(self) -> str:
        return self.plugin.name if self.plugin else Path(self.where).stem.rpartition(".")[2]


def load_plugins(folder: Path | None = None) -> list[LoadedPlugin]:
    """The app's own, then those in `folder`."""
    found: list[LoadedPlugin] = [_load(module, None) for module in BUILT_IN]
    if folder is not None and folder.is_dir():
        for path in sorted(folder.iterdir()):
            file = path / "__init__.py" if path.is_dir() else path
            if file.suffix == ".py" and file.exists() and not path.name.startswith(("_", ".")):
                found.append(_load(f"fxtreplay_plugin_{path.stem}", file))
    out, ids = [], set()
    for p in found:
        if p.plugin and p.plugin.id in ids:
            p = LoadedPlugin(p.where, problem=f"There is already a plugin with the id '{p.plugin.id}'.")
        if p.plugin:
            ids.add(p.plugin.id)
        out.append(p)
    return out


def _load(module_name: str, file: Path | None) -> LoadedPlugin:
    where = str(file.parent if file and file.name == "__init__.py" else file or module_name)
    try:
        if file is None:
            module = importlib.import_module(module_name)
        else:
            spec = importlib.util.spec_from_file_location(module_name, file)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module                   # so a plugin of several files can import its own
            spec.loader.exec_module(module)
        plugin = getattr(module, "plugin", None)
        if not isinstance(plugin, Plugin) or not getattr(plugin, "id", "") or not getattr(plugin, "name", ""):
            raise PluginError("It has no `plugin = ...` with an id and a name.")
        if plugin.api != API:
            raise PluginError(f"It is written for plugin version {plugin.api}; this app has {API}.")
        return LoadedPlugin(where, plugin)
    except PluginError as exc:
        problem = str(exc)
    except ModuleNotFoundError as exc:
        problem = f"It needs the Python package '{exc.name}', which isn't installed."
    except (Exception, SystemExit) as exc:                      # one bad plugin must not stop the app
        traceback.print_exc()
        problem = f"{type(exc).__name__}: {exc}"
    if file is not None:
        sys.modules.pop(module_name, None)
    return LoadedPlugin(where, problem=problem)


class PluginError(Exception):
    pass
