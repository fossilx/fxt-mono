"""Lines on the charts, dragged with a real mouse."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from fxtshell import AppInfo


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    from driver import Driver

    home = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(AppInfo, "config_dir", property(lambda self: home / "config"))
        m.setattr(AppInfo, "data_dir", property(lambda self: home / "data"))
        d = Driver()
        d.ready()
        d.settle()
        d.ideas.add(1)
        d.wait(500)
        yield d
        d.close()


def lines(d, id=None, tf=None):
    return [w for w in d.js("fxtMarks.where()") if (id is None or w["id"] == id) and (tf is None or w["tf"] == tf)]


def pans(d, action):
    """How often the 1-hour chart moved while `action` ran."""
    d.js("(window._pans = 0, window._off = fxtWorkspace.cell('c1').chart.on('viewport:changed', () => _pans++), 0)")
    action()
    return d.js("(window._off(), window._pans)")


def test_lines_show_on_every_chart_of_the_symbol(app):
    assert {(w["symbol"], w["tf"]) for w in lines(app)} == {("EURUSD", "60"), ("EURUSD", "15")}
    idea = app.ideas._ideas["idea-1"]
    assert {(w["id"], w["price"]) for w in lines(app)} == {("entry", idea.entry), ("stop", idea.stop), ("target", idea.target)}


def test_a_line_out_of_view_waits_at_the_edge(app):
    s = lines(app, "stop", "15")[0]
    assert s["off"] == "↓" and s["bottom"] - 60 < s["y"] < s["bottom"]
    app.drag(s["x"], s["y"], -60)                                   # its label can be dragged into view
    s = lines(app, "stop", "15")[0]
    assert s["off"] == "" and s["price"] == app.ideas._ideas["idea-1"].stop


def test_dragging_the_stop(app):
    before = app.ideas._ideas["idea-1"]
    seen, clicks = [], []
    app.charts.lineDragged.connect(lambda g, i, p: seen.append((g, i, p)))
    app.charts.lineClicked.connect(lambda g, i: clicks.append(i))
    s = lines(app, "stop", "15")[0]
    app.drag(s["x"], s["y"], 25)
    after = app.ideas._ideas["idea-1"]
    assert after.stop < before.stop and (after.entry, after.target) == (before.entry, before.target)
    assert len(seen) > 3 and all(g == "idea-1" and i == "stop" for g, i, _ in seen) and clicks == []
    # both charts and the text follow, and the line is where the mouse let go
    now = lines(app, "stop")
    assert {w["price"] for w in now} == {after.stop} and len({w["text"] for w in now}) == 1
    assert abs(next(w for w in now if w["tf"] == "15")["y"] - (s["y"] + 25)) <= 1.5
    assert after.stop == round(after.stop, 5)


def test_a_refused_move_goes_back(app):
    before = app.ideas._ideas["idea-1"]
    s = lines(app, "stop", "15")[0]
    entry = lines(app, "entry", "15")[0]
    app.drag(s["x"], s["y"], entry["y"] - s["y"] - 30)              # past the current price
    assert app.ideas._ideas["idea-1"] == before
    assert {w["price"] for w in lines(app, "stop")} == {before.stop}


def test_escape_cancels(app):
    before = app.ideas._ideas["idea-1"]
    s = lines(app, "target", "15")[0]
    app.drag(s["x"], s["y"], 20, release=False)
    assert lines(app, "target", "15")[0]["price"] != before.target
    QTest.keyClick(app.shell.window, Qt.Key.Key_Escape)
    app.wait(200)
    QTest.mouseRelease(app.shell.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(500, 300))
    app.wait(200)
    assert app.ideas._ideas["idea-1"] == before
    w = lines(app, "target", "15")[0]
    assert w["price"] == before.target and "+60.0" in w["text"]


def test_a_fixed_line_only_clicks(app):
    clicks = []
    app.charts.lineClicked.connect(lambda g, i: clicks.append((g, i)))
    before = app.ideas._ideas["idea-1"]
    e = lines(app, "entry", "60")[0]
    app.drag(e["x"], e["y"], 30)
    assert app.ideas._ideas["idea-1"] == before
    app.click(e["x"], e["y"])
    assert clicks == [("idea-1", "entry")]


def test_only_a_drag_elsewhere_moves_the_chart(app):
    s = lines(app, "stop", "60")[0]
    prices = [w["price"] for w in lines(app)]
    assert pans(app, lambda: app.drag(s["left"] + 300, s["top"] + 60, 0, dx=80)) > 0
    assert [w["price"] for w in lines(app)] == prices
    s = lines(app, "stop", "60")[0]
    assert pans(app, lambda: app.drag(s["x"], s["y"], 6, dx=60)) == 0
    assert app.ideas._ideas["idea-1"].stop != prices[1]


def test_lines_survive_reloading_and_clearing_indicators(app):
    app.player.stepForward()
    app.settle()
    app.feed.seek(app.feed.cursor - 1800)
    app.settle()
    app.ready()
    app.wait(500)
    assert len(lines(app)) == 6
    app.js("fxtWorkspace.cell('c2').chart.indicators().forEach(i => i.remove()), 0")
    app.wait(500)
    assert len(lines(app, tf="15")) == 3
    app.js("fxtWorkspace.cell('c4').chart.setMarket({symbol: 'EURUSD', timeframe: '240'}), 0")
    app.wait(1200)
    assert len(lines(app, tf="240")) == 3                            # a chart that switches to the symbol
    app.ideas.remove("idea-1")
    app.wait(300)
    assert lines(app) == [] and app.errors == []


def test_the_active_chart_is_reported(app):
    r = app.js("""(() => { fxtWorkspace.setActiveCell('c3'); return 0 })()""")
    app.wait(200)
    assert r == 0 and (app.charts.activeSymbol, app.charts.activeTimeframe) == ("GBPUSD", "240")
