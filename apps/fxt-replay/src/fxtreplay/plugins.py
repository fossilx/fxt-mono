"""Plugins: Python files that add indicators and sources. No Qt.

A plugin is a file `<name>.py`, or a folder `<name>` with an `__init__.py`, in the plugins folder. For
indicators it is enough that the file has their classes (see examples/trend_band.py). Anything else needs:

    from fxtreplay.plugins import Plugin

    class MyPlugin(Plugin):
        id = "my-plugin"
        name = "My plugin"

        def source_types(self):
            return [MySourceType()]          # see fxtreplay/sources/base.py and download.py

        def indicators(self):
            return [MyIndicator]             # the class; see fxtcharts/indicators/base.py

    plugin = MyPlugin()

The app's own sources are loaded the same way. A plugin that fails is left out, with the reason.
PLUGINS.md is the guide for users.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
import traceback
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from fxtcharts import indicators as charts_indicators
from fxtcharts.indicators import Indicator, IndicatorError

from .names import slugify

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

    def indicators(self) -> list[type[Indicator]]:
        return []


@dataclass(frozen=True, slots=True)
class LoadedPlugin:
    where: str                        # its file, or the module of one that comes with the app
    plugin: Plugin | None = None
    problem: str | None = None        # why it can't be used; with a `plugin`, that is the version from before
    source_types: tuple[SourceType, ...] = ()
    indicators: tuple[type[Indicator], ...] = ()

    @property
    def name(self) -> str:
        return self.plugin.name if self.plugin else Path(self.where).stem.rpartition(".")[2]


def load_plugins(folder: Path | None = None, before: Iterable[LoadedPlugin] = ()) -> list[LoadedPlugin]:
    """The app's own, then those in `folder`. `before` is what was loaded last time: where a file has a mistake
    now, the version that worked stays in use."""
    worked = {p.where: p for p in before if p.plugin}
    found = [_load(module, None) for module in BUILT_IN]
    if folder is not None and folder.is_dir():
        for path in sorted(folder.iterdir()):
            file = path / "__init__.py" if path.is_dir() else path
            if file.suffix == ".py" and file.exists() and not path.name.startswith(("_", ".")):
                found.append(_load(f"fxtreplay_plugin_{path.stem}", file))
    out: list[LoadedPlugin] = []
    taken: set[tuple[str, str]] = set()

    def clash(p: LoadedPlugin) -> str:
        """Why `p` can't be used next to the ones before it."""
        for kind, item_id in _ids(p):
            if (kind, item_id) in taken or kind == "indicator" and item_id in _bundled():
                return f"There is already {'an' if kind == 'indicator' else 'a'} {kind} with the id '{item_id}'."
        return ""

    for p in found:
        if problem := clash(p):
            p = LoadedPlugin(p.where, problem=problem)
        if p.problem and p.where in worked and not clash(worked[p.where]):
            p = replace(worked[p.where], problem=p.problem)
        taken.update(_ids(p))
        out.append(p)
    return out


def _ids(p: LoadedPlugin) -> list[tuple[str, str]]:
    if p.plugin is None:
        return []
    return [("plugin", p.plugin.id), *(("source type", t.id) for t in p.source_types),
            *(("indicator", i.id) for i in p.indicators)]


def _bundled() -> set[str]:
    return {i["id"] for i in charts_indicators.catalog() if not i["added"]}


def _load(module_name: str, file: Path | None) -> LoadedPlugin:
    where = str(file.parent if file and file.name == "__init__.py" else file or module_name)
    try:
        if file is None:
            module = importlib.import_module(module_name)
        else:
            _forget(module_name)
            spec = importlib.util.spec_from_file_location(module_name, file)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module                   # so a plugin of several files can import its own
            with _as_written():
                spec.loader.exec_module(module)
        plugin = getattr(module, "plugin", None)
        if plugin is None:
            plugin = _only_indicators(module, Path(where).stem)
        if not isinstance(plugin, Plugin) or not getattr(plugin, "id", "") or not getattr(plugin, "name", ""):
            raise PluginError("It has no indicators, and no `plugin = ...` with an id and a name.")
        if plugin.api != API:
            raise PluginError(f"It is written for plugin version {plugin.api}; this app has {API}.")
        indicators = tuple(plugin.indicators())
        ids = [i.id for i in indicators if hasattr(i, "id")]
        if twice := next((i for i in ids if ids.count(i) > 1), None):
            raise PluginError(f"Two of its indicators have the id '{twice}'.")
        for cls in indicators:
            charts_indicators.check(cls)
        types = tuple(plugin.source_types())
        if wrong := next((t for t in types if t.origin not in (None, "local", "web")), None):
            raise PluginError(f"The origin of '{wrong.name}' has to be \"local\" or \"web\", or be left out.")
        return LoadedPlugin(where, plugin, source_types=types, indicators=indicators)
    except (PluginError, IndicatorError) as exc:
        problem = str(exc)
    except ModuleNotFoundError as exc:
        problem = f"It needs the Python package '{exc.name}', which isn't installed."
    except SyntaxError as exc:
        problem = f"Line {exc.lineno} of {Path(exc.filename or where).name} isn't valid Python: {exc.msg}."
    except (Exception, SystemExit) as exc:                      # one bad plugin must not stop the app
        traceback.print_exc()
        lines = [f"line {f.lineno} of {Path(f.filename).name}: " for f in traceback.extract_tb(exc.__traceback__)
                 if file and Path(f.filename).is_relative_to(file.parent)]
        problem = f"{''.join(lines[-1:])}{type(exc).__name__}: {exc}"
        problem = problem[0].upper() + problem[1:]
    if file is not None:
        _forget(module_name)
    return LoadedPlugin(where, problem=problem)


def _only_indicators(module: object, name: str) -> Plugin | None:
    """A plugin for a file that has nothing but indicator classes."""
    own = [c for c in vars(module).values() if isinstance(c, type) and issubclass(c, Indicator)
           and c.__module__.startswith(module.__name__) and hasattr(c, "id")]
    if not own:
        return None
    plugin = Plugin()
    plugin.id, plugin.name = slugify(name), name
    plugin.indicators = lambda: list(dict.fromkeys(own))
    return plugin


def _forget(module_name: str) -> None:
    for name in [n for n in sys.modules if n == module_name or n.startswith(module_name + ".")]:
        del sys.modules[name]


@contextmanager
def _as_written() -> Iterator[None]:
    """Without compiled copies: they are only told apart by the second, so a quick edit could be missed."""
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        yield
    finally:
        sys.dont_write_bytecode = before


class PluginError(Exception):
    pass
