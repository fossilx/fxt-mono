from __future__ import annotations

import ast
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from fxt_journal.core.data import DataView, Interval, VisibilityViolation
from fxt_journal.core.model import OrderMode, Period, TimeRange
from fxt_journal.core.periods import NEW_YORK, forex_week, forex_weeks, is_fx_market_open, week_id
from fxt_journal.core.pages import single_page
from fxt_journal.core.strategy import PanelRow, PanelSpec
from fxt_journal.core.strategy import validate_session as _validate


def validate_session(periods, rows_by_period, mode):
    return _validate(periods, {k: single_page(v) for k, v in rows_by_period.items()}, mode)
from fxt_journal.core.synthetic import SyntheticSource

SYNTH_INTERVALS = [i for i in Interval if i not in (Interval.M1, Interval.M5)]   # synthetic: 15M+

UTC = timezone.utc
SRC = Path(__file__).resolve().parents[1] / "src" / "fxt_journal"


# --------------------------------------------------------------------------- forex weeks

def test_forex_week_summer_and_winter_utc_hours():
    summer = forex_week(date(2024, 7, 8))
    assert summer.start == datetime(2024, 7, 7, 21, 0, tzinfo=UTC)     # EDT: 17:00 = 21:00 UTC
    assert summer.end == datetime(2024, 7, 12, 21, 0, tzinfo=UTC)
    winter = forex_week(date(2024, 1, 8))
    assert winter.start == datetime(2024, 1, 7, 22, 0, tzinfo=UTC)     # EST: 17:00 = 22:00 UTC
    assert winter.end == datetime(2024, 1, 12, 22, 0, tzinfo=UTC)


@pytest.mark.parametrize("monday", [date(2024, 3, 11), date(2024, 11, 4)])
def test_forex_week_across_dst_transitions_is_still_17_00_new_york(monday):
    w = forex_week(monday)
    assert w.start.astimezone(NEW_YORK).hour == 17
    assert w.end.astimezone(NEW_YORK).hour == 17
    assert w.start.astimezone(NEW_YORK).weekday() == 6
    assert w.end.astimezone(NEW_YORK).weekday() == 4


def test_forex_weeks_year_rollover_and_week_53():
    weeks = forex_weeks(date(2020, 12, 21), date(2021, 1, 11))
    assert [week_id(w) for w in weeks] == ["2020-W52", "2020-W53", "2021-W01", "2021-W02"]
    for a, b in zip(weeks, weeks[1:]):
        assert b.start > a.end


def test_market_hours():
    assert not is_fx_market_open(datetime(2024, 7, 13, 12, tzinfo=UTC))       # Saturday
    assert is_fx_market_open(datetime(2024, 7, 10, 12, tzinfo=UTC))           # Wednesday


# --------------------------------------------------------------------------- validation

def _period(pid: str, a0: datetime, a1: datetime, r1: datetime) -> Period:
    return Period(id=pid, label=pid, analysis=TimeRange(start=a0, end=a1), reveal=TimeRange(start=a1, end=r1))


def _row(rid: str, rtype: str = "chart") -> PanelRow:
    return PanelRow(id=rid, title=rid, analysis=PanelSpec(type=rtype, state={}))


T0 = datetime(2024, 1, 1, tzinfo=UTC)
D = timedelta(days=1)


def test_validation_ok():
    ps = [_period("a", T0, T0 + D, T0 + 2 * D), _period("b", T0 + D, T0 + 2 * D, T0 + 3 * D)]
    assert validate_session(ps, {"a": [_row("main")], "b": [_row("main")]}, OrderMode.IN_ORDER) == []


def test_validation_reveal_past_next_cutoff_only_in_order():
    ps = [_period("a", T0, T0 + D, T0 + 5 * D), _period("b", T0 + D, T0 + 2 * D, T0 + 3 * D)]
    rows = {"a": [], "b": []}
    issues = validate_session(ps, rows, OrderMode.IN_ORDER)
    assert any("next period's cutoff" in i.message for i in issues)
    assert validate_session(ps, rows, OrderMode.SHUFFLED) == []


def test_validation_decreasing_cutoffs():
    ps = [_period("a", T0 + D, T0 + 2 * D, T0 + 2 * D + D), _period("b", T0, T0 + D, T0 + 2 * D)]
    assert any("cutoff earlier" in i.message for i in validate_session(ps, {}, OrderMode.IN_ORDER))


def test_validation_duplicate_ids_and_row_meaning():
    ps = [_period("a", T0, T0 + D, T0 + 2 * D), _period("a", T0 + D, T0 + 2 * D, T0 + 3 * D)]
    issues = validate_session(ps, {"a": [_row("main"), _row("main")]}, OrderMode.IN_ORDER)
    msgs = " ".join(i.message for i in issues)
    assert "duplicate period id" in msgs and "duplicate row id" in msgs

    ps = [_period("a", T0, T0 + D, T0 + 2 * D), _period("b", T0 + D, T0 + 2 * D, T0 + 3 * D)]
    issues = validate_session(ps, {"a": [_row("main", "chart")], "b": [_row("main", "table")]},
                              OrderMode.IN_ORDER)
    assert any("differs" in i.message for i in issues)


def test_row_id_format_enforced():
    with pytest.raises(ValueError):
        PanelRow(id="Main Chart", title="x", analysis=PanelSpec(type="chart", state={}))


# --------------------------------------------------------------------------- data

@pytest.fixture(scope="module")
def src():
    return SyntheticSource()


def test_synthetic_deterministic_and_overlap_consistent(src):
    a = datetime(2024, 2, 5, tzinfo=UTC)
    b = a + timedelta(days=10)
    df1 = src.bars("EURUSD", Interval.H1, a, b)
    df2 = SyntheticSource().bars("EURUSD", Interval.H1, a, b)
    assert df1.equals(df2)
    part = src.bars("EURUSD", Interval.H1, a + timedelta(days=3), b)
    assert part.equals(df1.filter(df1["time"] >= a + timedelta(days=3)))


@pytest.mark.parametrize("interval", SYNTH_INTERVALS)
def test_synthetic_ohlc_consistent_and_no_weekend_bars(src, interval):
    df = src.bars("GBPUSD", interval, datetime(2024, 3, 1, tzinfo=UTC), datetime(2024, 4, 15, tzinfo=UTC))
    assert df.height > 0
    assert (df["low"] <= df["open"]).all() and (df["low"] <= df["close"]).all()
    assert (df["high"] >= df["open"]).all() and (df["high"] >= df["close"]).all()
    for t in df["time"].to_list():
        assert is_fx_market_open(t), t
    assert (df["end"] > df["time"]).all()


def test_dataview_refuses_past_limit(src):
    limit = datetime(2024, 3, 8, 22, tzinfo=UTC)
    view = DataView(src, limit)
    with pytest.raises(VisibilityViolation):
        view.bars("EURUSD", Interval.H4, limit - timedelta(days=20), limit + timedelta(seconds=1))


def test_dataview_bar_close_rule_random(src):
    rng = random.Random(7)
    base = datetime(2024, 5, 1, tzinfo=UTC)
    for _ in range(25):
        limit = base + timedelta(minutes=15 * rng.randrange(0, 4 * 24 * 40))
        interval = rng.choice(SYNTH_INTERVALS)
        df = DataView(src, limit).bars("USDJPY", interval, limit - timedelta(days=15), limit)
        if df.height:
            assert df["end"].max() <= limit
            assert df["time"].max() < limit


# --------------------------------------------------------------------------- architecture

@pytest.mark.parametrize("package", ["core", "app", "themes", "settings", "strategies", "plugins", "icons", "sources", "platform_profile.py"])
def test_no_qt_imports_outside_front_end(package):
    target = SRC / package
    for path in ([target] if target.is_file() else target.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] in ("PySide6", "shiboken6") for n in names), path
