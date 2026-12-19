from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

import pytest
from pydantic import BaseModel

from fxt_journal.app.service import JournalService
from fxt_journal.app.store import SCHEMA_VERSION, SqliteStore
from fxt_journal.core.data import Interval
from fxt_journal.core.model import Period, Phase, Side, TimeRange
from fxt_journal.core.pages import AnalysisPage, GridCell, PeriodPages, SummaryGrid, SummaryPage, validate_pages
from fxt_journal.core.panels import chart_spec_state
from fxt_journal.core.periods import forex_weeks, week_id
from fxt_journal.core.strategy import PanelRow, PanelSpec, Strategy, StrategyValidationError, register
from fxt_journal.core.synthetic import SyntheticSource


def chart_row(rid: str, period: Period, reveal: bool = False) -> PanelRow:
    c = period.cutoff
    spec = PanelSpec(type="chart", state=chart_spec_state("EURUSD", Interval.H4, c - timedelta(weeks=2), c))
    rspec = PanelSpec(type="chart", state=chart_spec_state("EURUSD", Interval.H4, c - timedelta(weeks=1),
                                                           period.reveal.end)) if reveal else None
    return PanelRow(id=rid, title=rid.upper(), analysis=spec, reveal=rspec)


class PagedParams(BaseModel):
    weeks: int = 3


@register
class Paged(Strategy):
    id = "test_paged"
    version = 1
    name = "Paged (test)"
    Params = PagedParams
    with_extra = True              # flipped by a test to simulate a strategy change
    bad: str | None = None

    def periods(self, params):
        weeks = forex_weeks(date(2024, 1, 8), date(2024, 1, 8) + timedelta(weeks=params.weeks))
        return [Period(id=week_id(w), label=week_id(w), analysis=w, reveal=TimeRange(start=w.end, end=n.end))
                for w, n in zip(weeks, weeks[1:])]

    def pages(self, params, period):
        ctx = [chart_row("daily", period), chart_row("main", period, reveal=True)]
        exe = [chart_row("h1", period, reveal=True)]
        if type(self).with_extra:
            exe.append(chart_row("extra", period))
        if type(self).bad == "dup-row":
            exe.append(chart_row("main", period))
        if type(self).bad == "grid":
            return PeriodPages(analysis=[AnalysisPage(id="context", title="Context", rows=ctx)],
                               summary=SummaryPage(grid=SummaryGrid(cells=[GridCell(row="nope")])))
        return PeriodPages(
            analysis=[AnalysisPage(id="context", title="Higher timeframes", rows=ctx),
                      AnalysisPage(id="execution", title="Execution", rows=exe)],
            summary=SummaryPage(grid=SummaryGrid(columns=2, cells=[GridCell(row="main", col_span=2),
                                                                   GridCell(row="h1")]),
                                rows=[chart_row("stats", period)]))


@pytest.fixture(autouse=True)
def _reset():
    Paged.with_extra, Paged.bad = True, None
    yield
    Paged.with_extra, Paged.bad = True, None


def make(tmp_path):
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session("p", "test_paged", {})
    return svc, info


def test_period_view_has_pages_rows_summary_and_sections(tmp_path):
    svc, info = make(tmp_path)
    v = svc.load_period(info.id, info.current_period_id)
    assert [(p.id, p.kind) for p in v.pages] == [("context", "analysis"), ("execution", "analysis"),
                                                 ("summary", "summary"), ("reveal", "reveal")]
    assert v.pages[0].row_ids == ["daily", "main"] and v.pages[2].row_ids == ["stats"]
    assert {r.id: r.page for r in v.rows} == {"daily": "context", "main": "context", "h1": "execution",
                                              "extra": "execution", "stats": "summary"}
    assert v.current_page == "context"
    assert [(c.row, c.col_span) for c in v.summary.cells] == [("main", 2), ("h1", 1)]
    assert [s.id for s in v.reveal_sections] == ["context", "execution", "summary"]


def test_default_single_page_and_full_grid(tmp_path):
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session("w", "weekly_random", {"first_week": "2024-01-08", "last_week": "2024-02-05",
                                                     "data_seed": 1})
    v = svc.load_period(info.id, info.current_period_id)
    analysis_pages = [p for p in v.pages if p.kind == "analysis"]
    assert analysis_pages and v.summary.cells
    grid_rows = {c.row for c in v.summary.cells}
    assert grid_rows == {r.id for r in v.rows if r.page != "summary"}


@pytest.mark.parametrize("bad,expect", [("dup-row", "duplicate row id"), ("grid", "isn't on an analysis page")])
def test_page_validation(tmp_path, bad, expect):
    Paged.bad = bad
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    with pytest.raises(StrategyValidationError) as e:
        svc.create_session("p", "test_paged", {})
    assert expect in str(e.value)


def test_reserved_and_clashing_ids():
    p = Period(id="x", label="x", analysis=TimeRange(start=forex_weeks(date(2024, 1, 8), date(2024, 1, 8))[0].start,
                                                     end=forex_weeks(date(2024, 1, 8), date(2024, 1, 8))[0].end),
               reveal=TimeRange(start=forex_weeks(date(2024, 1, 8), date(2024, 1, 8))[0].end,
                                end=forex_weeks(date(2024, 1, 15), date(2024, 1, 15))[0].end))
    pages = PeriodPages(analysis=[AnalysisPage(id="summary", title="x", rows=[chart_row("context", p)]),
                                  AnalysisPage(id="context", title="y", rows=[])])
    msgs = " ".join(m for _, m in validate_pages(pages))
    assert "reserved" in msgs and "clashes with a page id" in msgs


def test_page_progress_saved_and_reveal_moves_to_reveal_page(tmp_path):
    svc, info = make(tmp_path)
    pid = info.current_period_id
    svc.set_page(info.id, pid, "execution")
    svc.set_page(info.id, pid, "summary")
    with pytest.raises(KeyError):
        svc.set_page(info.id, pid, "reveal")                  # not before Reveal
    svc2 = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    path = info.path
    svc.close_session(info.id)
    info2 = svc2.open_session(path)
    v = svc2.load_period(info2.id, pid)
    assert v.current_page == "summary"
    assert {p.id: p.visited for p in v.pages} == {"context": False, "execution": True, "summary": True,
                                                  "reveal": False}
    v = svc2.reveal(info2.id, pid)
    assert v.current_page == "reveal"
    svc2.set_page(info2.id, pid, "context")                   # pre-reveal pages stay reachable (locked)
    row = svc2.row_view(info2.id, pid, "main")
    assert row.analysis.locked


def test_has_notes_marks(tmp_path):
    svc, info = make(tmp_path)
    pid = info.current_period_id
    svc.save_note(info.id, pid, "h1", Phase.ANALYSIS, "entry idea")
    svc.save_note(info.id, pid, "", Phase.ANALYSIS, "overall")
    marks = {p.id: p.has_notes for p in svc.load_period(info.id, pid).pages}
    assert marks == {"context": False, "execution": True, "summary": True, "reveal": False}


def test_dropped_row_with_content_lands_on_other_page(tmp_path):
    svc, info = make(tmp_path)
    pid = info.current_period_id
    svc.save_note(info.id, pid, "extra", Phase.ANALYSIS, "keep me")
    svc.save_panel_state(info.id, pid, "extra", Side.ANALYSIS, {"viewport": None})
    path = info.path
    svc.close_session(info.id)
    Paged.with_extra = False                                  # the strategy dropped the row
    svc2 = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info2 = svc2.open_session(path)
    v = svc2.load_period(info2.id, pid)
    other = [r for r in v.rows if r.page == "other"]
    assert [(r.id, r.analysis_notes, r.orphan_has_state, r.analysis) for r in other] == [("extra", "keep me", True, None)]
    assert [p.id for p in v.pages] == ["context", "execution", "other", "summary", "reveal"]
    svc2.set_page(info2.id, pid, "other")


def test_ui_state_saved(tmp_path):
    svc, info = make(tmp_path)
    svc.set_ui(info.id, "sidebar_collapsed", True)
    svc.set_ui(info.id, "reveal_sections_collapsed", ["context"])
    with pytest.raises(ValueError):
        svc.set_ui(info.id, "evil", 1)
    path = info.path
    svc.close_session(info.id)
    svc2 = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info2 = svc2.open_session(path)
    assert svc2.load_period(info2.id, info2.current_period_id).ui == {
        "sidebar_collapsed": True, "reveal_sections_collapsed": ["context"]}


def test_schema_v1_file_upgrades_in_place(tmp_path):
    svc, info = make(tmp_path)
    path = info.path
    svc.close_session(info.id)
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE page_progress")
    conn.execute("DROP TABLE ui_state")
    conn.execute("DROP TABLE settings")
    conn.execute("UPDATE meta SET value = '1' WHERE key = 'schema_version'")
    conn.commit()
    conn.close()
    svc2 = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info2 = svc2.open_session(path)
    svc2.set_page(info2.id, info2.current_period_id, "summary")
    conn = sqlite3.connect(path)
    assert json.loads(conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0]) == SCHEMA_VERSION
    assert conn.execute("SELECT current FROM page_progress").fetchone()[0] == "summary"


def test_weekly_stats_table_and_visibility(tmp_path):
    from fxt_journal.core.data import VisibilityViolation
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session("w", "weekly_random", {"first_week": "2024-01-08", "last_week": "2024-02-05",
                                                     "data_seed": 3})
    pid = info.current_period_id
    v = svc.load_period(info.id, pid)
    assert v.summary.row_ids == ["stats"] and v.row("stats").analysis.type == "table"
    t = svc.table(info.id, pid, Side.ANALYSIS, "stats")
    assert [c.name for c in t.columns] == ["measure", "value", "pips"] and len(t.rows) == 8
    with pytest.raises(VisibilityViolation):
        svc.table(info.id, pid, Side.REVEAL, "stats")         # not before Reveal
    svc.reveal(info.id, pid)
    r = svc.table(info.id, pid, Side.REVEAL, "stats")
    assert r.rows != t.rows and r.caption.startswith("Following week")


class Peeking(Paged):
    id = "test_peeking"

    def pages(self, params, period):
        pages = super().pages(params, period)
        pages.summary.rows = [PanelRow(id="peek", title="peek",
                                       analysis=PanelSpec(type="table", state={"source": "peek"}))]
        return pages

    def compute(self, source, params, period, view, args):
        view.bars("EURUSD", Interval.H1, period.analysis.start, period.reveal.end)   # past the cutoff
        raise AssertionError("unreachable")


register(Peeking)


def test_table_computation_cannot_see_past_cutoff(tmp_path):
    from fxt_journal.core.data import VisibilityViolation
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path / "s"))
    info = svc.create_session("p", "test_peeking", {})
    with pytest.raises(VisibilityViolation):
        svc.table(info.id, info.current_period_id, Side.ANALYSIS, "peek")


def test_panel_dialog_split_saved_and_clamped(tmp_path):
    svc, info = make(tmp_path)
    svc.set_ui(info.id, "panel_dialog_split", 0.95)
    assert svc.load_period(info.id, info.current_period_id).ui["panel_dialog_split"] == 0.9
    svc.set_ui(info.id, "panel_dialog_split", 0.5)
    assert svc.load_period(info.id, info.current_period_id).ui["panel_dialog_split"] == 0.5
    with pytest.raises(ValueError):
        svc.set_ui(info.id, "panel_dialog_split", True)


def test_summary_layout_is_saved_and_clamped(tmp_path):
    from fxt_journal.app.service import JournalService
    from fxt_journal.app.store import SCHEMA_VERSION, SqliteStore
    from fxt_journal.core.synthetic import SyntheticSource
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path))
    info = svc.create_session("g", "weekly_random", {"first_week": "2024-01-08", "last_week": "2024-02-05", "data_seed": 1})
    svc.set_ui(info.id, "summary_layout", {"columns": 2, "col_weights": [1.6, 0.4], "row_heights": [420, 50, 9999],
                                           "junk": 1})
    path = info.path
    svc.close_session(info.id)
    info2 = svc.open_session(path)
    ui = svc.load_period(info2.id, info2.current_period_id).ui["summary_layout"]
    assert ui == {"columns": 2, "col_weights": [1.6, 0.4], "row_heights": [420, 120, 2000]}
    svc.set_ui(info2.id, "summary_layout", {})                     # reset = even
    assert svc.load_period(info2.id, info2.current_period_id).ui["summary_layout"] == {}
