from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from fxt_journal.app.service import JournalService, NavigationError
from fxt_journal.app.store import SqliteStore
from fxt_journal.core.data import Interval
from fxt_journal.core.model import Side
from fxt_journal.core.panels import Drawing
from fxt_journal.core.periods import forex_week, fx_bar_times
from fxt_journal.core.synthetic import SyntheticSource

PARAMS = {"symbol": "EURUSD", "bar_interval": "4H", "lookback_weeks": 4,
          "first_week": "2024-01-08", "last_week": "2024-03-25", "data_seed": 3}


@pytest.mark.parametrize("interval", [i for i in Interval if i not in (Interval.M1, Interval.M5)])   # synthetic: 15M+
@pytest.mark.parametrize("monday", ["2024-01-08", "2024-03-11", "2024-11-04"])   # winter, DST switch week, autumn
def test_calendar_grid_matches_data(interval, monday):
    week = forex_week(datetime.fromisoformat(monday).date())
    df = SyntheticSource().bars("EURUSD", interval, week.start, week.end)
    data_times = [t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t for t in df["time"].to_list()]
    grid = fx_bar_times(interval.nominal, interval is Interval.D1, week.start, week.end)
    assert grid == data_times


def test_drawing_point_counts():
    t = datetime(2024, 1, 8, tzinfo=timezone.utc)
    Drawing(id="a", kind="channel", points=[(t, 1.0), (t, 1.1), (t, 1.05)])
    with pytest.raises(ValidationError):
        Drawing(id="a", kind="trendline", points=[(t, 1.0)])
    with pytest.raises(ValidationError):
        Drawing(id="bad id!", kind="hline", points=[(t, 1.0)])


def make(tmp_path):
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session("d", "weekly_random", PARAMS)
    return svc, info.id, info.current_period_id


def test_drawings_saved_normalised_and_carried_to_reveal(tmp_path):
    svc, sid, pid = make(tmp_path)
    cutoff_s = svc.bars(sid, pid, Side.ANALYSIS, "main").limit
    drawings = [
        {"id": "d1", "kind": "ray", "points": [[cutoff_s - 3600 * 40, 1.05], [cutoff_s - 3600 * 8, 1.06]]},
        {"id": "d2", "kind": "text", "points": [[cutoff_s, 1.07]], "text": "target?"},
    ]
    svc.save_panel_state(sid, pid, "main", Side.ANALYSIS, {"drawings": drawings})

    row = next(r for r in svc._period_view(svc._session(sid), pid).rows if r.id == "main")
    saved = row.analysis.state["drawings"]
    assert [d["id"] for d in saved] == ["d1", "d2"]
    assert isinstance(saved[0]["points"][0][0], str)          # ISO time, not seconds
    assert row.reveal.carried == []                            # reveal hidden before Reveal

    svc.reveal(sid, pid)
    row = next(r for r in svc._period_view(svc._session(sid), pid).rows if r.id == "main")
    assert [d["id"] for d in row.reveal.carried] == ["d1", "d2"]
    with pytest.raises(NavigationError):                       # analysis is locked now
        svc.save_panel_state(sid, pid, "main", Side.ANALYSIS, {"drawings": []})
    # the reveal panel keeps its own drawings
    svc.save_panel_state(sid, pid, "main", Side.REVEAL,
                         {"drawings": [{"id": "r1", "kind": "hline", "points": [[cutoff_s, 1.0]]}]})
    row = next(r for r in svc._period_view(svc._session(sid), pid).rows if r.id == "main")
    assert [d["id"] for d in row.reveal.state["drawings"]] == ["r1"]
    assert [d["id"] for d in row.reveal.carried] == ["d1", "d2"]


def test_bad_drawing_rejected(tmp_path):
    svc, sid, pid = make(tmp_path)
    with pytest.raises(ValidationError):
        svc.save_panel_state(sid, pid, "main", Side.ANALYSIS,
                             {"drawings": [{"id": "x", "kind": "rect", "points": [[0, 1.0]]}]})


def test_future_times_only_on_analysis_and_after_cutoff(tmp_path):
    svc, sid, pid = make(tmp_path)
    a = svc.bars(sid, pid, Side.ANALYSIS, "main")
    assert a.future and min(a.future) >= a.limit
    assert max(b[0] for b in a.bars) < a.limit
    svc.reveal(sid, pid)
    r = svc.bars(sid, pid, Side.REVEAL, "main")
    assert r.future == []
    reveal_times = {b[0] for b in r.bars if b[0] >= a.limit}
    assert set(a.future) == reveal_times                     # analysis axis lands on the reveal bars


def test_viewport_and_drawings_saved_independently(tmp_path):
    svc, sid, pid = make(tmp_path)
    t = svc.bars(sid, pid, Side.ANALYSIS, "main").limit
    svc.save_panel_state(sid, pid, "main", Side.ANALYSIS,
                         {"drawings": [{"id": "h", "kind": "hline", "points": [[t, 1.0]]}]})
    svc.save_panel_state(sid, pid, "main", Side.ANALYSIS, {"viewport": {"from_time": t - 9e5, "to_time": t}})
    state = svc._session(sid).panel_state[(pid, "main", "analysis")]
    assert state["viewport"]["to_time"] == t and [d["id"] for d in state["drawings"]] == ["h"]


def test_row_view_is_current(tmp_path):
    from fxt_journal.core.model import Phase
    svc, sid, pid = make(tmp_path)
    t = svc.bars(sid, pid, Side.ANALYSIS, "main").limit
    svc.save_panel_state(sid, pid, "main", Side.ANALYSIS,
                         {"drawings": [{"id": "h", "kind": "hline", "points": [[t, 1.0]]}]})
    svc.save_note(sid, pid, "main", Phase.ANALYSIS, "fresh note")
    row = svc.row_view(sid, pid, "main")
    assert [d["id"] for d in row.analysis.state["drawings"]] == ["h"] and row.analysis_notes == "fresh note"


def test_style_and_fib_validated(tmp_path):
    svc, sid, pid = make(tmp_path)
    t = svc.bars(sid, pid, Side.ANALYSIS, "main").limit
    good = {"id": "f", "kind": "fib", "points": [[t - 86400, 1.0], [t, 1.1]],
            "style": {"color": "red", "width": 2, "dash": "dotted", "future_key": 1}}
    svc.save_panel_state(sid, pid, "main", Side.ANALYSIS, {"drawings": [good]})
    saved = svc._session(sid).panel_state[(pid, "main", "analysis")]["drawings"][0]
    assert saved["style"] == {"color": "red", "width": 2, "dash": "dotted"}
    with pytest.raises(ValidationError):
        svc.save_panel_state(sid, pid, "main", Side.ANALYSIS,
                             {"drawings": [{**good, "style": {"color": "#ff0000"}}]})


def test_panel_settings_merge(tmp_path):
    svc, sid, pid = make(tmp_path)
    svc.save_panel_settings(sid, "main", Side.ANALYSIS, {"style": "bars"})
    svc.save_panel_settings(sid, "main", Side.ANALYSIS, {"magnet": True})
    row = svc.row_view(sid, pid, "main")
    assert row.analysis.settings["style"] == "bars" and row.analysis.settings["magnet"] is True
    assert row.analysis.settings["show_carried"] is True


# ---------------------------------------------------------------- earlier drawings (spec 11)

def _line(i, t="2024-01-03T00:00:00Z"):
    return {"id": f"d{i}", "kind": "hline", "points": [[t, 1.05 + i / 100]]}


def test_imports_from_earlier_periods_without_cascading(tmp_path):
    from fxt_journal.app.service import JournalService, NavigationError
    from fxt_journal.app.store import SqliteStore
    from fxt_journal.core.model import Side
    from fxt_journal.core.synthetic import SyntheticSource
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path))
    info = svc.create_session("i", "weekly_random", {"first_week": "2024-01-08", "last_week": "2024-03-04", "data_seed": 1})
    sid = info.id
    ids = []
    for i in range(3):                                     # weeks 1-3: one drawing each, then move on
        pid = svc.session_info(sid).current_period_id
        ids.append(pid)
        svc.save_panel_state(sid, pid, "h1", Side.ANALYSIS, {"drawings": [_line(i)]})
        svc.reveal(sid, pid)
        if i == 1:
            svc.save_panel_state(sid, pid, "h1", Side.REVEAL, {"drawings": [_line(9)]})
        svc.next_period(sid)
    w4 = svc.session_info(sid).current_period_id
    h1 = svc.load_period(sid, w4).row("h1").analysis
    # default 1: only week 3's own drawing, never what week 3 itself imported
    assert [d["src"]["period"] for d in h1.imported] == [ids[2]] and h1.imported[0]["points"][0][1] == 1.07
    assert h1.imports["periods"] == 1 and not h1.imports["override"]
    assert all(d["id"].startswith("imp-") for d in h1.imported)
    assert h1.state["drawings"] == []                       # nothing saved into week 4

    # a per-period override of 3, newest first, with ages
    svc.save_panel_state(sid, w4, "h1", Side.ANALYSIS, {"import_periods": 3})
    got = svc.imported_drawings(sid, w4, "h1", Side.ANALYSIS)
    assert [(d["src"]["period"], d["src"]["age"]) for d in got["imported"]] == [(ids[2], 1), (ids[1], 2), (ids[0], 3)]
    assert got["imports"]["override"] and [x["period"] for x in got["imports"]["sources"]] == ids[::-1]
    # the row default can include reveal-chart drawings
    svc.save_panel_settings(sid, "h1", Side.ANALYSIS, {"import_reveal": True})
    sides = [(d["src"]["period"], d["src"]["side"]) for d in svc.imported_drawings(sid, w4, "h1", Side.ANALYSIS)["imported"]]
    assert (ids[1], "reveal") in sides
    # 0 turns it off; the first period has nothing before it
    svc.save_panel_state(sid, w4, "h1", Side.ANALYSIS, {"import_periods": 0})
    assert svc.imported_drawings(sid, w4, "h1", Side.ANALYSIS)["imported"] == []
    assert svc.load_period(sid, ids[0]).row("h1").analysis.imported == []
    # a locked (completed) panel may change only its import count
    svc.save_panel_state(sid, ids[1], "h1", Side.ANALYSIS, {"import_periods": 2})
    with pytest.raises(NavigationError):
        svc.save_panel_state(sid, ids[1], "h1", Side.ANALYSIS, {"drawings": []})


def test_imports_never_come_from_later_or_unanalyzed_periods(tmp_path):
    from fxt_journal.app.service import JournalService
    from fxt_journal.app.store import SqliteStore
    from fxt_journal.core.model import OrderMode, Side
    from fxt_journal.core.synthetic import SyntheticSource
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path))
    info = svc.create_session("s", "weekly_random", {"first_week": "2024-01-08", "last_week": "2024-03-04", "data_seed": 1},
                              OrderMode.SHUFFLED, seed=5)
    sid = info.id
    served = []
    for _ in range(4):
        pid = svc.session_info(sid).current_period_id
        served.append(pid)
        svc.save_panel_state(sid, pid, "h1", Side.ANALYSIS, {"drawings": [_line(len(served))], "import_periods": 20})
        svc.reveal(sid, pid)
        svc.next_period(sid)
    s = svc.open[sid]
    for pid in served + [svc.session_info(sid).current_period_id]:
        srcs = [d["src"]["period"] for d in svc.imported_drawings(sid, pid, "h1", Side.ANALYSIS)["imported"]]
        assert all(s.periods[q].cutoff <= s.periods[pid].cutoff for q in srcs)          # never later in time
        assert all(q in served for q in srcs)                                            # only analyzed ones
