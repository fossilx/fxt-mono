import json
import subprocess
import sys

import pytest

from fxtcharts import ChartSpec, Line, Marker, StartLayout
from fxtcharts.marks import group
from fxtcharts.service import ChartService


def test_answers_are_json(feed):
    svc = ChartService(feed)
    hello = json.loads(json.dumps(svc.handle("hello", {}), allow_nan=False))
    assert hello["symbols"][0] == {
        "id": "EURUSD", "ticker": "EURUSD", "source": "", "name": "", "description": "Euro / US Dollar", "type": "forex",
        "pip": 0.0001, "tick": 1e-05, "digits": 5, "timezone": "America/New_York", "hours": "24x7",
        "timeframes": feed.timeframes, "usual": "60"}
    bb = next(i for i in hello["indicators"] if i["id"] == "bbands")
    assert [i["type"] for i in bb["inputs"]] == ["int", "float", "string", "color"]
    rows = svc.handle("bars", {"symbol": "EURUSD", "tf": "60", "limit": 3})
    assert len(rows) == 3 and rows[-1][0] <= feed.cursor * 1000
    json.dumps(svc.handle("indicator", {"id": "sma", "symbol": "EURUSD", "tf": "60", "params": {},
                                        "start": 0, "end": rows[-1][0]}), allow_nan=False)
    with pytest.raises(ValueError):
        svc.handle("__init__", {})


def test_updates_only_cover_watched_series(feed):
    svc = ChartService(feed)
    svc.watch([["EURUSD", "60"], ["USDJPY", "D"]])
    before = feed.cursor
    feed.step("15")
    u = svc.updates(before)
    assert set(u["bars"]) == {"EURUSD|60", "USDJPY|1D"} and u["cursor"] == feed.cursor * 1000


def test_start_layout_is_made_to_fit_the_feed(feed):
    start = StartLayout(2, 2, (ChartSpec("USDJPY", "240"), ChartSpec("NOPE", "7")))
    charts = ChartService(feed, start=start).start.charts
    assert [(c.symbol, c.timeframe) for c in charts] == [
        ("USDJPY", "240"), ("EURUSD", "60"), ("USDJPY", "240"), ("USDJPY", "240")]
    for bad in (lambda: StartLayout(5, 1), lambda: StartLayout(1, 1, (ChartSpec("A"), ChartSpec("B")))):
        with pytest.raises(ValueError):
            bad()


def test_marks_are_sent_in_milliseconds_and_need_unique_ids():
    g = group("t", "EURUSD", [Line("stop", 1.08, start=100)], [Marker("in", 100, 1.09)])
    p = json.loads(json.dumps(g.payload()))
    assert p["lines"][0]["start"] == p["markers"][0]["time"] == 100_000
    with pytest.raises(ValueError, match="unique"):
        group("t", "EURUSD", [Line("a", 1), Line("a", 2)])


def test_no_qt_outside_the_qt_package():
    code = ("import sys, fxtcharts, fxtcharts.service, fxtcharts.demo.synthetic;"
            "assert not [m for m in sys.modules if m.startswith('PySide6')]")
    subprocess.run([sys.executable, "-c", code], check=True)
