from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from fxt_journal.core import panels as core_panels
from fxt_journal.core import strategy as core_strategy
from fxt_journal.plugins.manager import PluginManager, version_ok

PANEL_PLUGIN = '''
from typing import ClassVar
from pydantic import BaseModel
from fxt_journal.core.panels import PanelType
from fxt_journal.plugins import Plugin, QtRenderer
from pathlib import Path

class GaugeState(BaseModel):
    value: float = 0

class GaugeSettings(BaseModel):
    pass

class GaugeType(PanelType):
    State: ClassVar[type[BaseModel]] = GaugeState
    Settings: ClassVar[type[BaseModel]] = GaugeSettings

class Gauges(Plugin):
    id = "{pid}"
    name = "Gauges"
    version = "{version}"
    def panel_types(self):
        return [GaugeType(type_id="{ptype}", x_kind="category", fidelity="full")]
    def qt_renderers(self):
        return {{"{ptype}": QtRenderer(qml=Path(__file__).parent / "Gauge.qml")}}

plugin = Gauges()
'''

STRATEGY_PLUGIN = '''
from datetime import date, timedelta
from pydantic import BaseModel
from fxt_journal.core.model import Period, TimeRange
from fxt_journal.core.periods import forex_weeks, week_id
from fxt_journal.core.strategy import PanelRow, PanelSpec, Strategy
from fxt_journal.plugins import Plugin

class P(BaseModel):
    weeks: int = 2

class GaugeStrategy(Strategy):
    id = "{sid}"
    version = 1
    name = "Gauge strategy"
    Params = P
    panel_types = ("{ptype}",)
    def periods(self, params):
        w = forex_weeks(date(2024, 1, 8), date(2024, 1, 29))
        return [Period(id=week_id(a), label=week_id(a), analysis=a, reveal=TimeRange(start=a.end, end=b.end))
                for a, b in zip(w, w[1:])]
    def rows(self, params, period):
        return [PanelRow(id="g", title="g", analysis=PanelSpec(type="{ptype}", state={{"value": 1}}))]

class Strats(Plugin):
    id = "{pid}"
    name = "Strats"
    version = "1.0"
    requires = {requires}
    def strategies(self):
        return [GaugeStrategy]
'''


def write(folder: Path, name: str, src: str) -> None:
    d = folder / name
    d.mkdir(parents=True)
    (d / "__init__.py").write_text(textwrap.dedent(src))


@pytest.fixture
def clean_registries():
    from fxt_journal.plugins import load_plugins
    load_plugins()                      # the app's own (bundled) plugins are part of the baseline
    panels, strategies = dict(core_panels.PANEL_TYPES), dict(core_strategy._REGISTRY)
    yield
    core_panels.PANEL_TYPES.clear(); core_panels.PANEL_TYPES.update(panels)
    core_strategy._REGISTRY.clear(); core_strategy._REGISTRY.update(strategies)


def test_version_specs():
    assert version_ok("1.2.0", ">=1.2") and version_ok("1.10", ">1.9") and not version_ok("0.9", ">=1.0")
    assert version_ok("1.4", ">=1.0,<2") and not version_ok("2.0", ">=1.0,<2") and version_ok("1.0", "1.0")


def test_strategy_plugin_can_use_another_plugins_panel_type(tmp_path, clean_registries):
    # "a-strats" sorts before "z-gauges": passes, not discovery order, make this work
    write(tmp_path, "a_strats", STRATEGY_PLUGIN.format(pid="a-strats", sid="gauge_strat", ptype="gauge",
                                                       requires='{"z-gauges": ">=0.2"}'))
    write(tmp_path, "z_gauges", PANEL_PLUGIN.format(pid="z-gauges", version="0.3.1", ptype="gauge"))
    mgr = PluginManager(folder=tmp_path, use_entry_points=False).load()
    st = {s.id: s for s in mgr.statuses()}
    assert st["a-strats"].state == "loaded" and st["a-strats"].strategies == ["gauge_strat"]
    assert st["z-gauges"].panel_types == ["gauge"] and "gauge" in mgr.renderers
    assert mgr.strategy_plugin["gauge_strat"] == "a-strats"
    assert {s.source for s in mgr.statuses()} == {"bundled", "folder"}

    # the strategy works end to end
    from fxt_journal.app.service import JournalService
    from fxt_journal.core.synthetic import SyntheticSource
    svc = JournalService(SyntheticSource())
    info = svc.create_session("g", "gauge_strat", {})
    assert svc.load_period(info.id, info.current_period_id).row("g").analysis.type == "gauge"


def test_missing_or_old_requirement_makes_plugin_unavailable(tmp_path, clean_registries):
    write(tmp_path, "needs_missing", STRATEGY_PLUGIN.format(pid="needs-missing", sid="s1", ptype="gauge",
                                                            requires='{"nope": ">=1"}'))
    write(tmp_path, "needs_new", STRATEGY_PLUGIN.format(pid="needs-new", sid="s2", ptype="gauge2",
                                                        requires='{"old-gauges": ">=2"}'))
    write(tmp_path, "old_gauges", PANEL_PLUGIN.format(pid="old-gauges", version="1.5", ptype="gauge2"))
    st = {s.id: s for s in PluginManager(folder=tmp_path, use_entry_points=False).load().statuses()}
    assert st["needs-missing"].state == "unavailable" and "'nope'" in st["needs-missing"].reason
    assert st["needs-new"].state == "unavailable" and "found 1.5" in st["needs-new"].reason
    assert "s1" not in core_strategy._REGISTRY and "s2" not in core_strategy._REGISTRY


def test_strategy_needing_unknown_panel_type_is_skipped(tmp_path, clean_registries):
    write(tmp_path, "lonely", STRATEGY_PLUGIN.format(pid="lonely", sid="lonely_s", ptype="hologram", requires="{}"))
    st = PluginManager(folder=tmp_path, use_entry_points=False).load().status["lonely"]
    assert st.state == "loaded" and st.strategies == [] and "hologram" in st.reason


def test_broken_disabled_duplicate_and_api(tmp_path, clean_registries):
    write(tmp_path, "broken", "raise RuntimeError('boom')\n")
    write(tmp_path, "dup", PANEL_PLUGIN.format(pid="core-panels", version="9", ptype="x"))
    write(tmp_path, "future", "from fxt_journal.plugins import Plugin\nclass F(Plugin):\n    id='future'\n"
                              "    name='F'\n    api=99\nplugin=F()\n")
    write(tmp_path, "off", PANEL_PLUGIN.format(pid="off", version="1", ptype="offtype"))
    (tmp_path / "notes.txt").write_text("ignored")
    mgr = PluginManager(folder=tmp_path, disabled={"off"}, use_entry_points=False).load()
    by_loc = {Path(s.location).name: s for s in mgr.statuses() if s.source == "folder"}
    assert by_loc["broken"].state == "error" and "boom" in by_loc["broken"].reason
    assert by_loc["dup"].state == "error" and "already has the id" in by_loc["dup"].reason
    assert by_loc["future"].state == "unavailable" and "API 99" in by_loc["future"].reason
    assert by_loc["off"].state == "disabled" and "offtype" not in core_panels.PANEL_TYPES
    assert mgr.status["core-panels"].state == "loaded"          # the bundled one wins


def test_session_names_the_missing_plugin(tmp_path, clean_registries):
    from fxt_journal.app.service import JournalService
    from fxt_journal.app.store import SqliteStore
    from fxt_journal.core.synthetic import SyntheticSource
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session("w", "weekly_random", {"first_week": "2024-01-08", "last_week": "2024-01-22",
                                                     "data_seed": 1})
    path = info.path
    svc.close_session(info.id)
    import sqlite3, json
    conn = sqlite3.connect(path)
    assert json.loads(conn.execute("SELECT value FROM meta WHERE key='strategy_plugin'").fetchone()[0]) == {
        "id": "weekly-random", "version": "2.0.0"}
    conn.execute("UPDATE meta SET value = ? WHERE key = 'strategy_id'", (json.dumps("gone"),))
    conn.execute("UPDATE meta SET value = ? WHERE key = 'strategy_plugin'",
                 (json.dumps({"id": "acme", "version": "1.2"}),))
    conn.commit(); conn.close()
    with pytest.raises(KeyError) as e:
        JournalService(SyntheticSource(), SqliteStore(tmp_path / "s")).open_session(path)
    assert "needs the plugin 'acme'" in str(e.value) and "isn't installed" in str(e.value)


def test_bundled_example_folder_plugin_loads(tmp_path, clean_registries):
    import shutil
    shutil.copytree(Path(__file__).parent.parent / "examples" / "plugins" / "hello_strategy", tmp_path / "hello_strategy")
    mgr = PluginManager(folder=tmp_path, use_entry_points=False).load()
    assert mgr.status["hello-strategy"].state == "loaded" and mgr.status["hello-strategy"].strategies == ["hello_week"]
    from fxt_journal.app.service import JournalService
    from fxt_journal.core.synthetic import SyntheticSource
    svc = JournalService(SyntheticSource())
    info = svc.create_session("h", "hello_week", {"weeks": 3})
    assert [r.id for r in svc.load_period(info.id, info.current_period_id).rows] == ["h1"]
