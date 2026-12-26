"""One chart over the whole grid, and back."""

import pytest
from PySide6.QtCore import Qt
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


def toggle(d):
    QTest.keyClick(d.shell.window, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    d.wait(500)


def enlarged(d):
    return d.js("fxtWorkspace.maximizedCell || null")


def stop_line(d, tf):
    return next(w for w in d.js("fxtMarks.where()") if w["id"] == "stop" and w["tf"] == tf)


def select(d, tf):
    s = stop_line(d, tf)
    d.click((s["left"] + s["right"]) / 2, (s["top"] + s["bottom"]) / 2)


def test_the_key_enlarges_the_selected_chart_and_restores_the_grid(app):
    small = stop_line(app, "15")
    select(app, "15")
    toggle(app)
    big = stop_line(app, "15")
    assert enlarged(app) == "c2"
    assert big["right"] - big["left"] > 1.8 * (small["right"] - small["left"])
    toggle(app)
    back = stop_line(app, "15")
    assert enlarged(app) is None and (back["left"], back["right"]) == (small["left"], small["right"])


def test_lines_can_be_dragged_while_enlarged(app):
    toggle(app)
    before = app.ideas._ideas["idea-1"].stop
    s = stop_line(app, "15")
    app.drag(s["x"], s["y"], -40)
    after = app.ideas._ideas["idea-1"].stop
    assert after > before
    toggle(app)
    assert stop_line(app, "60")["price"] == after               # the hidden chart followed


def test_it_stays_enlarged_while_the_clock_moves(app):
    toggle(app)
    app.player.stepForward()
    app.settle()
    assert enlarged(app) == "c2"
    app.player.stepBack()                                       # builds the workspace again
    app.settle()
    app.ready()
    assert enlarged(app) == "c2"
    toggle(app)
    assert enlarged(app) is None and len(app.js("fxtWorkspace.cells().map(c => c.id)")) == 4
    assert app.errors == []
