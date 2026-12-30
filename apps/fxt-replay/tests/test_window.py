"""The real window, driven with a mouse and a keyboard. The tests build on each other, in order."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from fxtshell import AppInfo


@pytest.fixture(scope="module")
def ui(tmp_path_factory):
    from ui import Ui

    base = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as m:
        m.delenv("FXTLAKE_DATA", raising=False)
        m.setattr(AppInfo, "config_dir", property(lambda self: base / "config"))
        m.setattr(AppInfo, "data_dir", property(lambda self: base / "data"))
        u = Ui()
        yield u
        u.close()


def engine(ui):
    return ui.s._session.engine


def test_create_a_session(ui):
    ui.click("newSession")
    ui.click("createSession")
    assert ui.home.current is None and ui.shows("sessionProblem")                # no name yet
    ui.type("sessionName", "London")
    ui.type("startDate", "2025-03-03")
    ui.type("endDate", "2025-06-30")
    ui.click("createSession")
    assert ui.s is not None, ui.said
    ui.ready()
    assert ui.js("fxtWorkspace.cells().map(c => c.symbol + ' ' + c.timeframe)") == ["EURUSD 240", "EURUSD 60"]


def test_a_new_trade_with_stop_and_target(ui):
    ui.click("stopAdd")
    ui.click("targetAdd")
    before = ui.s.ticket._exits["stop"]
    ui.drag(ui.lines("ticket", "stop")[1], 25)                                   # drag it on the chart
    stop = ui.s.ticket._exits["stop"]
    assert stop < before and ui.s.ticket.view["stop"] == f"{stop:.5f}"
    ui.click("sellSide")                                                         # both change sides
    v = ui.s.ticket.view
    assert float(v["stop"]) > float(v["entry"]) > float(v["target"])
    ui.click("buySide")
    assert ui.s.ticket._exits["stop"] == pytest.approx(stop, abs=2e-5)
    ui.type("sizeField", "0.25")
    assert ui.s.ticket.view["sizeText"] == "0.25 lots"
    ui.click("placeTrade")
    trade, = engine(ui).open_trades
    assert (trade.units, trade.stop) == (25_000, pytest.approx(stop, abs=2e-5)) and trade.target
    assert not ui.lines("ticket", "stop") and len(ui.lines(f"trade-{trade.id}", "stop")) == 2


def test_a_number_being_typed_counts_when_buying(ui):
    ui.click("sizeField")
    QTest.keyClick(ui.shell.window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    for c in "0.3":
        QTest.keyClick(ui.shell.window, c)
    ui.click("placeTrade")
    second = engine(ui).open_trades[-1]
    assert second.units == 30_000
    ui.click(f"closeTrade{second.id}")
    ui.click("confirmClose")
    assert [t.id for t in engine(ui).closed_trades] == [second.id]


def test_dragging_the_stop_of_a_trade(ui):
    trade, = engine(ui).open_trades
    ui.drag(ui.lines(f"trade-{trade.id}", "stop")[1], 15)
    moved = engine(ui).trade(trade.id).stop
    assert moved < trade.stop
    ui.drag(ui.lines(f"trade-{trade.id}", "stop")[1], -400)                      # above the price: refused
    assert engine(ui).trade(trade.id).stop == moved and ui.lines(f"trade-{trade.id}", "stop")[1]["price"] == moved
    ui.s.setExit(trade.id, "target", "")
    assert engine(ui).trade(trade.id).target is None
    ui.s.setExit(trade.id, "stop", f"{moved - 0.001:.5f}")
    assert engine(ui).trade(trade.id).stop == round(moved - 0.001, 5)


def test_going_back_asks_first(ui):
    ui.s.player.step = "15"
    ui.click("stepForward")
    ui.settle()
    ui.click("stepBack")                                                         # nothing happened in that step
    ui.settle()
    assert not ui.shows("confirmYes")
    ui.click("stepForward")
    ui.settle()
    trade, = engine(ui).open_trades
    ui.s.setExit(trade.id, "stop", f"{trade.stop - 0.0005:.5f}")
    ui.click("stepBack")
    assert ui.shows("confirmYes") and engine(ui).trade(trade.id).stop != trade.stop
    ui.click("confirmYes")
    ui.settle()
    assert engine(ui).trade(trade.id).stop == trade.stop and len(ui.s._session.file.undone()) == 1


def test_playing(ui):
    before = ui.s._session.feed.cursor
    ui.s.player.speed = 20
    ui.click("play")
    ui.wait(1500)
    ui.click("play")
    assert not ui.s.player.playing
    moved = ui.s._session.feed.cursor - before
    assert moved >= 3 * 900 and engine(ui).now == ui.s._session.feed.cursor * 1000
    ui.settle()


def test_reopening(ui):
    trades, now, ids = engine(ui).open_trades, engine(ui).now, ui.s.openIds
    ui.home.closeSession()
    ui.wait(400)
    assert ui.shows("newSession") and not ui.shows("chartView")
    ui.home.askToOpen("london")
    ui.ready()
    assert (engine(ui).open_trades, engine(ui).now, ui.s.openIds) == (trades, now, ids)
    assert len(ui.lines(f"trade-{ids[0]}", "entry")) == 2


def test_a_long_move_with_an_open_trade(ui):
    ui.s.setExit(ui.s.openIds[0], "stop", "")
    assert ui.s.player.goTo("2025-06-02 12:00") == "" and ui.s.player.travelling
    ui.until(lambda: not ui.s.player.travelling, what="arrived")
    ui.settle()
    assert ui.s.player.clockUtc.startswith("Mon 02 Jun 2025  12:00") and len(ui.s.openIds) == 1
    assert "runs from" in ui.s.player.goTo("2026-01-01") and "Use a date" in ui.s.player.goTo("soon")


def test_risk_sizing(ui):
    ui.s.ticket.setMode("risk")
    assert "needs a stop" in ui.s.ticket.view["problem"]
    ui.s.ticket.addExit("stop")
    v = ui.s.ticket.view
    assert v["problem"] == "" and "(1.00%)" in v["risk"]


def test_another_symbol(ui):
    ui.s.charts.activeChart("USDJPY", "60")
    v = ui.s.ticket.view
    assert v["symbol"] == "USDJPY" and v["stop"] == "" and len(v["bid"].split(".")[1]) == 3
    ui.s.ticket.setMode("lots")
    ui.s.ticket.place()
    assert len(ui.s.openIds) == 2 and ui.s.openTrades[str(ui.s.openIds[1])]["symbol"] == "USDJPY"


def test_the_new_session_form_leaves_the_open_one_alone(ui):
    QTest.keyClick(ui.shell.window, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    ui.wait(300)
    assert ui.shows("createSession") and ui.s is not None
    QTest.keyClick(ui.shell.window, Qt.Key.Key_Escape)
    ui.wait(300)
    assert not ui.shows("createSession") and ui.shows("placeTrade")


def test_sources(ui):
    ui.home.closeSession()
    ui.wait(400)
    ui.click("newSource")
    ui.type("sourceName", "Wide")
    ui.click("saveSource")                                                       # a lake without a folder can be saved
    assert [s["name"] for s in ui.home.sources] == ["Made-up prices", "Wide"]
    result = ui.home.testSource("fxt-lake", "{}")
    assert not result["ok"] and "folder" in result["text"]
    ui.home.saveSource("made-up", "Made-up prices", "synthetic", '{"spread": "3"}')
    ui.home.askToOpen("london")
    ui.wait(300)
    assert ui.s is None and ui.shows("confirmYes")                               # its settings changed: ask
    ui.click("confirmYes")
    assert ui.s is not None, ui.said
    ui.ready()
    assert ui.s._session.spec.source.params == {"spread": 3.0}


def test_no_warnings(ui):
    ui.home.closeSession()
    ui.wait(400)
    assert [t for t in ui.printed if ".qml" in t and "crosshair sync" not in t or "Error" in t] == []
