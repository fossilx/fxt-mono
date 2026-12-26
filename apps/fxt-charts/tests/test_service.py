import json
import subprocess
import sys

import pytest

from fxtcharts.service import ChartService


def test_answers_are_json(feed):
    svc = ChartService(feed)
    hello = json.loads(json.dumps(svc.handle("hello", {}), allow_nan=False))
    assert hello["symbols"][0] == {"ticker": "EURUSD", "description": "Euro / US Dollar", "type": "forex",
                                   "pip": 0.0001, "tick": 1e-05}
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


def test_state_round_trip(feed, tmp_path):
    svc = ChartService(feed, tmp_path / "sub" / "workspace.json")
    assert svc.load_state() is None
    svc.save_state('{"version": 1}')
    assert svc.load_state() == '{"version": 1}'
    svc.state_file.write_text("{broken")
    assert svc.load_state() is None


def test_no_qt_outside_the_qt_package():
    code = ("import sys, fxtcharts.service, fxtcharts.core.synthetic;"
            "assert not [m for m in sys.modules if m.startswith('PySide6')]")
    subprocess.run([sys.executable, "-c", code], check=True)
