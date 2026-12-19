from __future__ import annotations

import sqlite3
import time

import pytest

from fxt_journal.app.service import JournalService, NavigationError
from fxt_journal.app.store import SqliteStore
from fxt_journal.core.model import OrderMode, PeriodStatus, Phase, Side
from fxt_journal.core.notes import extract_tags
from fxt_journal.core.synthetic import SyntheticSource

PARAMS = {"symbol": "EURUSD", "bar_interval": "4H", "lookback_weeks": 4,
          "first_week": "2024-01-08", "last_week": "2024-03-25"}


# --------------------------------------------------------------------------- tags

@pytest.mark.parametrize("text,expected", [
    ("gap filled #gaps and #Setup/Breakout", ["gaps", "setup/breakout"]),
    ("# Heading\n## sub\n#tag", ["tag"]),
    ("#1 #2024 #2024-gap #a1", ["2024-gap", "a1"]),
    ("`#notatag` and\n```\n#nope\n```\n#yes", ["yes"]),
    ("[see](pin:main?x=1#frag) #real", ["real"]),
    ("word#nottag C# #ok #OK", ["ok"]),
    ("trailing #slash/ #dash-", ["slash", "dash"]),
])
def test_extract_tags(text, expected):
    assert [t for t, _ in extract_tags(text)] == expected


def test_extract_tags_keeps_first_spelling():
    assert extract_tags("#Gaps then #gaps") == [("gaps", "Gaps")]


# --------------------------------------------------------------------------- sqlite store

@pytest.fixture()
def folder(tmp_path):
    return tmp_path / "sessions"


def make(folder):
    return JournalService(SyntheticSource(), SqliteStore(folder))


def test_session_file_roundtrip(folder):
    svc = make(folder)
    info = svc.create_session("EURUSD weekly", "weekly_random", PARAMS)
    assert info.path and info.path.endswith(".fxj")
    pid = info.current_period_id
    svc.save_panel_state(info.id, pid, "main", Side.ANALYSIS, {"viewport": {"from_time": 1.0, "to_time": 2.0}})
    svc.save_row_layout(info.id, "main", {"height": 480})
    svc.save_panel_settings(info.id, "main", Side.ANALYSIS, {"style": "bars"})
    svc.save_note(info.id, pid, "main", Phase.ANALYSIS, "looks like a range #range")
    svc.save_note(info.id, pid, "", Phase.ANALYSIS, "expect breakout up #breakout")
    svc.save_note(info.id, None, None, None, "session finding #range")
    svc.set_bookmark(info.id, pid, True, "interesting")
    svc.reveal(info.id, pid)

    # a fresh service (as after an app restart) sees everything
    svc2 = make(folder)
    [summary] = svc2.list_sessions()
    assert summary.name == "EURUSD weekly" and summary.bookmarks == 1 and summary.completed == 0
    info2 = svc2.open_session(summary.path)
    view = svc2.load_period(info2.id, pid)
    assert view.status is PeriodStatus.ANALYZED and view.bookmarked and view.bookmark_label == "interesting"
    main = view.row('main')
    assert main.analysis.state["viewport"] == {"from_time": 1.0, "to_time": 2.0}
    assert main.analysis.settings["style"] == "bars"
    assert main.layout.height == 480
    assert main.analysis_notes == "looks like a range #range"
    assert view.analysis_notes == "expect breakout up #breakout"
    assert svc2.session_notes(info2.id) == "session finding #range"
    tags = {t.tag: t.count for t in svc2.tags(info2.id)}
    assert tags == {"range": 2, "breakout": 1}


def test_note_tag_index_in_file(folder):
    svc = make(folder)
    info = svc.create_session("t", "weekly_random", PARAMS)
    pid = info.current_period_id
    svc.save_note(info.id, pid, "main", Phase.ANALYSIS, "#a #b")
    svc.save_note(info.id, pid, "main", Phase.ANALYSIS, "#b #c")        # re-parsed on save
    conn = sqlite3.connect(info.path)
    assert sorted(r[0] for r in conn.execute("SELECT tag FROM note_tags")) == ["b", "c"]


def test_edited_after_reveal_marker(folder):
    svc = make(folder)
    info = svc.create_session("t", "weekly_random", PARAMS)
    pid = info.current_period_id
    svc.save_note(info.id, pid, "main", Phase.ANALYSIS, "before")
    assert svc.load_period(info.id, pid).row('main').analysis_edited_after_reveal is None
    svc.reveal(info.id, pid)
    svc.save_note(info.id, pid, "main", Phase.REVEAL, "reveal notes don't get a marker")
    assert svc.load_period(info.id, pid).row('main').analysis_edited_after_reveal is None
    svc.save_note(info.id, pid, "main", Phase.ANALYSIS, "before (edited)")
    assert svc.load_period(info.id, pid).row('main').analysis_edited_after_reveal is not None


def test_completed_period_notes_stay_editable(folder):
    svc = make(folder)
    info = svc.create_session("t", "weekly_random", PARAMS)
    pid = info.current_period_id
    svc.reveal(info.id, pid)
    svc.next_period(info.id)
    svc.save_note(info.id, pid, "main", Phase.REVEAL, "figured out why later")
    assert svc.load_period(info.id, pid).row('main').reveal_notes == "figured out why later"
    with pytest.raises(NavigationError):
        svc.save_panel_state(info.id, pid, "main", Side.REVEAL, {"viewport": {"from_time": 1.0}})


def test_bookmarks_only_on_reached_periods(folder):
    svc = make(folder)
    info = svc.create_session("t", "weekly_random", PARAMS)
    future = svc.periods(info.id)[3].id
    with pytest.raises(NavigationError):
        svc.set_bookmark(info.id, future, True)
    svc.set_bookmark(info.id, info.current_period_id, True, "x")
    assert [b.label for b in svc.bookmarks(info.id)] == ["x"]
    svc.set_bookmark(info.id, info.current_period_id, False)
    assert svc.bookmarks(info.id) == []


def test_rename_duplicate_delete(folder):
    svc = make(folder)
    info = svc.create_session("Original", "weekly_random", PARAMS, OrderMode.SHUFFLED, seed=7)
    svc.reveal(info.id, info.current_period_id)
    svc.rename_session(info.path, "Renamed")
    copy = svc.duplicate_session(info.path)
    assert copy.name == "Renamed (copy)" and copy.completed == 0 and copy.seed == 7
    names = sorted(s.name for s in svc.list_sessions())
    assert names == ["Renamed", "Renamed (copy)"]
    # same shuffled order in the duplicate
    order_a = [p.id for p in svc.periods(info.id)]
    cinfo = svc.open_session(copy.path)
    assert [p.id for p in svc.periods(cinfo.id)] == order_a
    svc.delete_session(copy.path)
    assert [s.name for s in svc.list_sessions()] == ["Renamed"]
    assert list((folder / ".trash").glob("*.fxj"))


def test_unreadable_file_is_listed_with_error(folder):
    folder.mkdir(parents=True)
    (folder / "junk.fxj").write_text("not sqlite")
    svc = make(folder)
    [item] = svc.list_sessions()
    assert item.error


def test_list_sorted_by_recent_open(folder):
    svc = make(folder)
    a = svc.create_session("A", "weekly_random", PARAMS)
    time.sleep(0.01)
    b = svc.create_session("B", "weekly_random", PARAMS)
    svc.close_session(a.id)
    svc.close_session(b.id)
    time.sleep(0.01)
    svc.open_session(a.path)
    svc2 = make(folder)
    assert [s.name for s in svc2.list_sessions()] == ["A", "B"]


# --------------------------------------------------------------------------- data seed / renamed strategy

def test_blank_data_seed_is_chosen_once_and_saved(folder):
    svc = make(folder)
    info = svc.create_session("t", "weekly_random", PARAMS)              # no data_seed given
    seed = svc.open[info.id].params.data_seed
    assert seed is not None and f"seed {seed}" in info.summary
    pid = info.current_period_id
    before = svc.bars(info.id, pid, Side.ANALYSIS, "main").bars
    svc2 = make(folder)
    info2 = svc2.open_session(info.path)
    assert svc2.open[info2.id].params.data_seed == seed
    assert svc2.bars(info2.id, pid, Side.ANALYSIS, "main").bars == before   # same data after reopening


def test_same_seed_same_data_different_seed_different_data(folder):
    svc = make(folder)
    a = svc.create_session("a", "weekly_random", {**PARAMS, "data_seed": 123})
    b = svc.create_session("b", "weekly_random", {**PARAMS, "data_seed": 123})
    c = svc.create_session("c", "weekly_random", {**PARAMS, "data_seed": 124})
    pid = a.current_period_id
    bars = [svc.bars(x.id, pid, Side.ANALYSIS, "main").bars for x in (a, b, c)]
    assert bars[0] == bars[1] and bars[0] != bars[2]


def test_sessions_saved_under_old_strategy_id_still_open(folder):
    svc = make(folder)
    info = svc.create_session("legacy", "weekly_review", PARAMS)          # old id resolves via alias
    assert info.strategy_name == "Weekly Random"
    assert [s.id for s in svc.list_strategies()].count("weekly_random") == 1   # listed once


# --------------------------------------------------------------------------- row heights

def test_row_default_height_resolution():
    from fxt_journal.core.panels import DEFAULT_ROW_HEIGHT, row_default_height
    assert row_default_height(380, "chart") == 380            # strategy value wins
    assert row_default_height(None, "chart") == 360           # panel type default
    assert row_default_height(None, "unknown") == DEFAULT_ROW_HEIGHT


def test_row_height_reset_and_clamp(folder):
    svc = make(folder)
    info = svc.create_session("t", "weekly_random", PARAMS)
    pid = info.current_period_id
    svc.save_row_layout(info.id, "main", {"height": 99999})
    assert svc.load_period(info.id, pid).row('main').layout.height == 2000     # clamped
    svc.save_row_layout(info.id, "main", {"height": None})                 # reset
    row = svc.load_period(info.id, pid).row('main')
    assert row.layout.height is None and row.default_height == 380
