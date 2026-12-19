from __future__ import annotations

import json
from datetime import timedelta

import pytest

from fxt_journal.app.service import JournalService, NavigationError
from fxt_journal.core.data import VisibilityViolation
from fxt_journal.core.model import OrderMode, PeriodStatus, Phase, Side
from fxt_journal.core.synthetic import SyntheticSource
from fxt_journal.settings import AppSettings, SettingsStore
from fxt_journal.themes import ThemeRegistry

PARAMS = {"symbol": "EURUSD", "bar_interval": "4H", "lookback_weeks": 4,
          "first_week": "2024-01-08", "last_week": "2024-03-25"}


@pytest.fixture()
def svc():
    return JournalService(SyntheticSource())


def test_flow_analysis_reveal_next(svc):
    info = svc.create_session("t", "weekly_random", PARAMS)
    pid = info.current_period_id
    view = svc.load_period(info.id, pid)
    assert view.phase is Phase.ANALYSIS and view.status is PeriodStatus.PENDING
    assert [r.id for r in view.rows] == ["daily", "main", "h1", "m15", "stats"]
    assert view.row('main').reveal is not None and not view.row('main').reveal.visible

    bars = svc.bars(info.id, pid, Side.ANALYSIS, "main")
    assert bars.bars and max(b[0] for b in bars.bars) < view.cutoff.timestamp()
    with pytest.raises(VisibilityViolation):
        svc.bars(info.id, pid, Side.REVEAL, "main")

    view = svc.reveal(info.id, pid)
    assert view.phase is Phase.REVEAL and view.row('main').analysis.locked
    rb = svc.bars(info.id, pid, Side.REVEAL, "main")
    assert max(b[0] for b in rb.bars) > view.cutoff.timestamp()
    with pytest.raises(NavigationError):
        svc.save_panel_state(info.id, pid, "main", Side.ANALYSIS, {"viewport": {"from_time": 1.0}})

    nxt = svc.next_period(info.id)
    assert nxt != pid and svc.load_period(info.id, pid).status is PeriodStatus.COMPLETE


def test_no_jumping_ahead(svc):
    info = svc.create_session("t", "weekly_random", PARAMS)
    future = svc.periods(info.id)[3]
    assert not future.reachable and future.label is None
    with pytest.raises(NavigationError):
        svc.load_period(info.id, future.id)
    with pytest.raises(NavigationError):
        svc.bars(info.id, future.id, Side.ANALYSIS, "main")


def test_state_saved_per_period_and_layout_by_row_id(svc):
    info = svc.create_session("t", "weekly_random", PARAMS)
    pid = info.current_period_id
    svc.save_panel_state(info.id, pid, "main", Side.ANALYSIS, {"viewport": {"from_time": 1.0, "to_time": 2.0}})
    svc.save_row_layout(info.id, "main", {"height": 500, "notes_collapsed": True})
    assert svc.load_period(info.id, pid).row('main').analysis.state["viewport"]["to_time"] == 2.0
    svc.reveal(info.id, pid)
    nxt = svc.next_period(info.id)
    row = svc.load_period(info.id, nxt).row('main')
    assert row.analysis.state.get("viewport") is None              # state is per period
    assert row.layout.height == 500 and row.layout.notes_collapsed  # layout carries forward


def test_state_cannot_widen_range(svc):
    info = svc.create_session("t", "weekly_random", PARAMS)
    pid = info.current_period_id
    original = svc.load_period(info.id, pid).row('main').analysis.state["range"]
    svc.save_panel_state(info.id, pid, "main", Side.ANALYSIS,
                         {"range": {"start": original["start"], "end": "2030-01-01T00:00:00Z"}})
    assert svc.load_period(info.id, pid).row('main').analysis.state["range"] == original


def test_shuffled_order_is_seeded(svc):
    a = svc.create_session("a", "weekly_random", PARAMS, OrderMode.SHUFFLED, seed=42)
    b = svc.create_session("b", "weekly_random", PARAMS, OrderMode.SHUFFLED, seed=42)
    assert [p.id for p in svc.periods(a.id)] == [p.id for p in svc.periods(b.id)]
    c = svc.create_session("c", "weekly_random", PARAMS, OrderMode.IN_ORDER)
    assert [p.id for p in svc.periods(c.id)] == sorted(p.id for p in svc.periods(c.id))


def test_strategy_info_has_schema(svc):
    info = {s.id: s for s in svc.list_strategies()}["weekly_random"]
    assert "symbol" in info.params_schema["properties"]
    assert info.params_defaults["bar_interval"] == "4H"


# --------------------------------------------------------------------------- themes & settings

def test_builtin_themes_resolve():
    reg = ThemeRegistry()
    ids = [t.id for t in reg.list()]
    assert {"dark", "light", "midnight"} <= set(ids)
    dark = reg.resolve("dark")
    assert dark.chart["background"] == dark.colors["surface"]       # @token resolved
    light = reg.resolve("light")
    assert light.mode == "light" and light.chart["upCandle"] == light.colors["positive"]


def test_user_theme_extends_and_bad_theme_skipped(tmp_path):
    (tmp_path / "ocean.json").write_text(json.dumps(
        {"id": "ocean", "name": "Ocean", "extends": "dark", "colors": {"accent": "#00aacc"},
         "chart": {"cutoffMarker": "@accent"}}))
    (tmp_path / "broken.json").write_text(json.dumps(
        {"id": "broken", "name": "Broken", "extends": "dark", "chart": {"grid": "@nope"}}))
    reg = ThemeRegistry(tmp_path)
    assert reg.resolve("ocean").chart["cutoffMarker"] == "#00aacc"
    assert "broken" not in [t.id for t in reg.list()]
    assert any("broken.json" in w for w in reg.warnings)


def test_settings_roundtrip(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    s = AppSettings(theme_id="light")
    s.fonts.mono_ligatures = False
    store.save(s)
    assert store.load() == s
    (tmp_path / "s.json").write_text("{not json")
    assert store.load() == AppSettings() and store.warning


# --------------------------------------------------------------------------- platform profile

from fxt_journal import platform_profile as pp  # noqa: E402


@pytest.mark.parametrize("plat,env,expected,side", [
    ("linux", {"XDG_CURRENT_DESKTOP": "KDE"}, "chevrons", "right"),
    ("win32", {}, "windows", "right"),
    ("darwin", {}, "mac", "left"),
])
def test_platform_defaults(plat, env, expected, side):
    p = pp.resolve("auto", platform=plat, env=env)
    assert p.window_buttons == expected == p.window_buttons_default
    assert p.button_side == side
    assert p.primary_modifier == ("Cmd" if plat == "darwin" else "Ctrl")


def test_platform_user_choice_wins_and_desktop_parsed():
    p = pp.resolve("mac", platform="linux", env={"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"})
    assert p.window_buttons == "mac" and p.button_side == "left"
    assert p.desktop == "ubuntu" and p.window_buttons_default == "chevrons"
    assert pp.resolve("bogus", platform="win32", env={}).window_buttons == "windows"


def test_dark_theme_window_button_tokens_resolve_per_theme():
    reg = ThemeRegistry()
    dark, light = reg.resolve("dark"), reg.resolve("light")
    assert dark.colors["windowButtonBg"] == dark.colors["border"]
    assert light.colors["windowButtonBg"] == light.colors["border"]     # @ref resolves in the child theme
