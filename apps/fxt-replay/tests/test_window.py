"""The real window, driven with a mouse and a keyboard. The tests build on each other, in order."""

import json
import shutil
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from conftest import add_toy
from fxtreplay.qt.download import Download
from fxtreplay.sources import SourceError
from fxtshell import AppInfo


@pytest.fixture(scope="module")
def ui(tmp_path_factory):
    from ui import Ui

    base = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as m:
        m.delenv("FXTLAKE_DATA", raising=False)
        m.setattr(AppInfo, "config_dir", property(lambda self: base / "config"))
        m.setattr(AppInfo, "data_dir", property(lambda self: base / "data"))
        add_toy(base / "config", base, m)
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
    assert ui.js("fxtWorkspace.cells().map(c => c.symbol + ' ' + c.timeframe)") == ["made_up:EURUSD 240", "made_up:EURUSD 60"]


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
    ui.s.setValue("trade", trade.id, "target", "")
    assert engine(ui).trade(trade.id).target is None
    ui.s.setValue("trade", trade.id, "stop", f"{moved - 0.001:.5f}")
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
    ui.s.setValue("trade", trade.id, "stop", f"{trade.stop - 0.0005:.5f}")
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


def test_charts_follow_a_theme_chosen_while_closed(ui):
    look = "(c => [c.layout.background, c.candles.wickUpColor, c.candles.upColor])(fxtWorkspace.getState().charts[0].rendererConfig)"
    theme = ui.shell.theme
    before, chart = ui.js(look), dict(theme.chart)
    assert before == [chart["background"], chart["upCandle"], chart["upCandle"]] and before[0] != theme.c["surface"]
    ui.js("(fxtWorkspace.cells()[0].chart.renderer.applyConfig({candles: {upColor: '#123456'}}), 0)")
    assert ui.js(look)[2] == '#123456'
    ui.wait(1000)                                                                # the layout is saved a moment later
    ui.home.closeSession()
    ui.wait(400)
    theme.select("light")
    ui.home.askToOpen("london")
    ui.ready()
    now = ui.js(look)
    assert now[:2] == [theme.chart["background"], theme.chart["upCandle"]] != before[:2]
    assert now[2] == '#123456'                                                    # a color the user picked
    theme.select("dark")
    ui.wait(200)


def test_a_long_move_with_an_open_trade(ui):
    ui.s.setValue("trade", ui.s.openIds[0], "stop", "")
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
    ui.s.charts.activeChart("made-up:USDJPY", "60")
    v = ui.s.ticket.view
    assert v["symbol"] == "USDJPY" and v["stop"] == "" and len(v["bid"].split(".")[1]) == 3
    ui.s.ticket.setMode("lots")
    ui.s.ticket.place()
    assert len(ui.s.openIds) == 2 and ui.s.openTrades[str(ui.s.openIds[1])]["symbol"] == "USDJPY"


def test_a_pending_order(ui):
    ui.s.message.connect(ui.said.append)
    ui.s.problem.connect(ui.said.append)
    for trade in engine(ui).open_trades:
        ui.s.closeTrade(trade.id, ui.s.lotsOf(trade.id, 100), "")
    ui.s.charts.activeChart("made-up:EURUSD", "60")
    ui.wait(100)
    ui.click("atPrice")
    ui.click("stopAdd")
    v = ui.s.ticket.view
    assert v["type"] == "limit" and float(v["stop"]) < float(v["price"]) < float(v["ask"])
    ui.click("sellSide")                                                         # the same price is now a stop order
    assert ui.s.ticket.view["type"] == "stop" and float(ui.s.ticket.view["stop"]) > float(v["price"])
    ui.click("buySide")
    room = ui.s.ticket._price - ui.s.ticket._exits["stop"]
    ui.drag(ui.lines("ticket", "entry")[0], 20)                                  # the stop comes along
    assert ui.s.ticket._price < float(v["price"])
    assert ui.s.ticket._price - ui.s.ticket._exits["stop"] == pytest.approx(room, abs=2e-5)
    ui.click("placeTrade")
    order, = engine(ui).orders
    assert order.type == "limit" and not ui.lines("ticket", "entry") and not ui.s.ticket.view["pending"]
    ui.drag(ui.lines(f"order-{order.id}", "entry")[0], 15)
    moved, = engine(ui).orders
    assert moved.price < order.price and moved.price - moved.stop == pytest.approx(order.price - order.stop, abs=2e-5)
    ui.type(f"order{order.id}units", "0.5")
    assert engine(ui).orders[0].units == 50_000
    ui.type(f"order{order.id}price", "2")                                        # above the market: refused
    assert engine(ui).orders[0].price == moved.price and "below" in ui.said[-1]


def test_the_note_box(ui):
    order, = engine(ui).orders
    ui.s.setValue("order", order.id, "target", f"{order.price + 0.01:.5f}")
    ui.wait(100)
    assert "target to" in ui.s.noteBox["text"] and ui.shows("noteBox")
    ui.click("changeNote")
    for c in "why not":
        QTest.keyClick(ui.shell.window, c)
    first = engine(ui).events[-1].seq
    ui.s.setValue("order", order.id, "target", "")                               # the next change keeps what was typed
    ui.wait(100)
    assert next(e for e in engine(ui).events if e.seq == first).note == "why not"
    assert "target removed" in ui.s.noteBox["text"]
    ui.click("skipNote")
    assert not ui.shows("noteBox") and engine(ui).events[-1].note == ""
    assert any(e.note == "why not" for e in ui.s._session.file.events())


def test_an_order_is_filled(ui):
    order, = engine(ui).orders
    price = engine(ui).quote(order.symbol).ask - 0.0001
    ui.s.setValue("order", order.id, "price", f"{price:.5f}")
    ui.s.player.step = "15"
    for _ in range(40):
        if ui.s.openIds:
            break
        ui.click("stepForward")
        ui.settle()
    assert ui.s.orderIds == [] and any("order filled at" in t for t in ui.said)


def test_trailing_and_closing_a_part(ui):
    if not ui.s.openIds:                                                         # its stop may have been hit already
        ui.click("placeTrade")
    trade = engine(ui).open_trades[0]
    ui.type(f"trade{trade.id}trail", "20")
    trade = engine(ui).trade(trade.id)
    assert trade.trail == pytest.approx(0.002) and trade.stop
    ui.s.setValue("trade", trade.id, "stop", "")                                 # refused while it trails
    assert engine(ui).trade(trade.id).stop == trade.stop
    ui.click(f"closeTrade{trade.id}")
    ui.click("close50")
    ui.click("confirmClose")
    left = engine(ui).trade(trade.id)
    assert left.open_units == trade.units // 2 and ui.shows("banked")
    ui.wait(300)
    ui.click(f"closeTrade{trade.id}")
    ui.type("closeSize", "9")
    ui.click("confirmClose")                                                     # more than there is
    assert engine(ui).trade(trade.id).open_units == left.open_units
    ui.click("close100")
    ui.click("confirmClose")
    assert not engine(ui).trade(trade.id).is_open


def test_cancelling_an_order(ui):
    ui.click("atPrice")
    ui.click("placeTrade")
    order, = engine(ui).orders
    ui.click(f"cancelOrder{order.id}")
    assert engine(ui).orders == [] and "cancelled" in ui.s.noteBox["text"]
    ui.s.answerNote(ui.s.noteBox["seq"], "changed my mind")
    assert engine(ui).events[-1].note == "changed my mind" and not ui.s.noteBox


def test_looking_back_at_a_trade(ui):
    done = engine(ui).closed_trades
    ui.click("allTrades")
    assert len(ui.s.review.trades) == len(done) and ui.s.review.stats[0] == {"label": "Trades", "value": str(len(done)), "sign": 0}
    trade = done[-1]
    shown = []
    ui.s.charts.rangeShown.connect(shown.append)
    ui.click(f"closed{trade.id}")
    ui.until(lambda: shown, what="the charts scrolled")
    assert shown == [""] and ui.shows("tradeResult")
    ui.wait(300)
    assert ui.lines("chosen", "entry")
    first, last = ui.js("(r => [r.from, r.to])(fxtWorkspace.cells()[0].chart.getVisibleRange())")
    assert first <= trade.at and last < engine(ui).now + 40 * 4 * 3_600_000
    ui.type("tagsField", "breakout,  London , breakout")
    assert engine(ui).trade(trade.id).tags == ("breakout", "London")
    opened = ui.s.review.history[0]
    ui.click(f"note{opened['seq']}")
    for c in "too early":
        QTest.keyClick(ui.shell.window, c)
    QTest.keyClick(ui.shell.window, Qt.Key.Key_Return)
    ui.wait(200)
    assert ui.s.review.history[0]["note"] == "too early"
    ui.s.review.addNote("a lesson")
    assert ui.s.review.history[-1]["note"] == "a lesson"
    ui.click("back")
    ui.type("tradeFilter", "london early")
    assert [t["id"] for t in ui.s.review.trades] == [trade.id]
    ui.s.review.setFilter("nothing like this")
    assert ui.s.review.trades == [] == ui.s.review.stats
    ui.s.review.setFilter("")
    ui.click("back")
    assert ui.shows("placeTrade") and not ui.lines("chosen", "entry")


def test_a_trade_that_is_undone_while_shown(ui):
    ui.wait(900)
    ui.click("stepForward")
    ui.settle()
    before = ui.s._session.feed.cursor
    ui.click("stepForward")
    ui.settle()
    ui.click("placeTrade")
    trade = engine(ui).open_trades[-1]
    ui.click(f"details{trade.id}")
    assert ui.s.review.trade["open"] and ui.shows("tradeResult")
    ui.s.player.rewind(before)
    ui.settle()
    assert ui.s.review.view == "" and ui.shows("placeTrade")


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
    assert [s["name"] for s in ui.home.sources] == ["fxt:synthetic", "Wide"]
    result = ui.home.testSource("fxt-lake", "{}")
    assert not result["ok"] and "folder" in result["text"]
    ui.home.saveSource("made-up", "fxt:synthetic", "synthetic", '{"spread": "3"}')
    ui.home.askToOpen("london")
    ui.wait(300)
    assert ui.s is None and ui.shows("confirmYes")                               # its settings changed: ask
    ui.click("confirmYes")
    assert ui.s is not None, ui.said
    ui.ready()
    assert ui.s._session.spec.trading.source.params == {"spread": 3.0}


CHARTS = "fxtWorkspace.cells().map(c => c.symbol + ' ' + c.timeframe)"


@pytest.mark.parametrize("kind", ["fxt-lake", "synthetic", "dukascopy"])
def test_editing_a_source(ui, kind):
    """Dukascopy's description wraps so close to the edge that the dialog once kept resizing itself forever."""
    ui.home.closeSession()
    ui.wait(300)
    assert ui.home.saveSource("", "Own", kind, "{}") == ""
    ui.wait(200)
    ui.click("edit Own")
    ui.wait(400)
    ui.type("sourceName", "Own 2")
    ui.click("saveSource")
    ui.wait(300)
    row = next(s for s in ui.home.sources if s["name"] == "Own 2")
    ui.home.removeSource(row["id"])


def test_a_session_with_a_downloaded_reference(ui, monkeypatch, tmp_path):
    ui.home.closeSession()
    ui.wait(300)
    assert ui.home.saveSource("", "Indices", "toy", "{}") == ""
    hold = tmp_path / "hold"
    hold.touch()
    monkeypatch.setenv("TOY_HOLD", str(hold))
    made = {"name": "Mixed", "source": "made-up", "start": "2025-03-03", "end": "2025-03-28", "history_days": 730,
            "rows": 1, "cols": 2, "symbols": ["indices:^SPX"], "account": {},
            "charts": [{"symbol": "made-up:EURUSD", "timeframe": t} for t in ("240", "60")]}
    assert ui.home.createSession(json.dumps(made)) == ""
    ui.until(lambda: ui.home.download, what="download started")
    ui.until(lambda: ui.shows("downloadText"), what="the bar")
    assert ui.home.createSession("{}") and ui.s is None                         # one at a time
    ui.wait(400)                                                                 # the dialog's backdrop fades away
    ui.click("stopDownload")
    assert ui.home.download.get("stopping", True)                                # unless it has already stopped
    hold.unlink()
    ui.until(lambda: not ui.home.download, what="stopped")
    assert ui.s is None and "stopped" in ui.said[-1] and not ui.shows("stopDownload")
    ui.home.askToOpen("mixed")                                                   # goes on where it was
    ui.until(lambda: ui.s is not None, what="opened")
    ui.ready()


def test_sources_say_where_their_prices_come_from(ui):
    ui.home.closeSession()
    ui.wait(300)
    ui.home.saveSource("made-up", "a<b & c", "synthetic", '{"spread": "3"}')
    row = next(r for r in ui.home.sessions if r["slug"] == "mixed")              # a session follows the name
    assert row["sources"] == [{"text": "a<b & c", "note": "local"}, {"text": "Indices", "note": ""}]
    text = ui.on("source a<b & c", "return item.text")
    assert text.startswith("a&lt;b &amp; c <font") and "(local)</font>" in text
    assert ui.on("source Indices", "return item.text") == "Indices"              # its type doesn't say
    ui.home.saveSource("made-up", "fxt:synthetic", "synthetic", '{"spread": "3"}')
    ui.home.askToOpen("mixed")
    ui.until(lambda: ui.s is not None, what="opened")
    ui.ready()
    assert [s["text"] for s in ui.home.currentSources] == ["fxt:synthetic", "Indices"]


def test_stopping_a_download_at_the_last_moment(ui):
    d = Download(lambda report: [], "Late", ui.home)
    ends = []
    d.finished.connect(lambda: ends.append(d.cancelled))
    work = threading.Thread(target=d._run)
    work.start()
    work.join()                                      # it is done, but the app hasn't heard of it yet
    d.stop()
    ui.until(lambda: ends, what="its end")
    assert ends == [True]


def test_a_reference_chart(ui):
    ui.js("(fxtWorkspace.cells()[1].chart.setMarket({symbol: 'indices:^SPX', timeframe: '60'}), 0)")
    ui.until(lambda: ui.js(CHARTS)[1].endswith(" D"), what="its lowest timeframe")   # it has no hourly bars
    assert ui.js(CHARTS) == ["made_up:EURUSD 240", "indices:^SPX D"]
    ui.s.charts.activeChart("indices:^SPX", "1D")
    ui.wait(200)
    assert ui.shows("referenceOnly") and not ui.shows("placeTrade")
    feed = ui.s._session.feed
    ui.s.player.step = "1D"
    for _ in range(3):
        ui.click("stepForward")
        ui.settle()
    ui.js("(fxtWorkspace.cells()[1].chart.addNativeIndicator('fxt.sma'), 0)")
    ui.until(lambda: ui.js("[...fxtIndicators].some(i => i.held && !i.busy)"), what="an indicator on it")
    assert ui.js("[...fxtIndicators].map(i => i.ctx.bars().at(-1).time)[0]") == feed.bars("indices:^SPX", "1D").time[-1] * 1000
    ui.s.charts.activeChart("made-up:EURUSD", "240")
    ui.wait(100)
    ui.click("placeTrade")
    assert engine(ui).open_trades[0].symbol == "made-up:EURUSD"
    assert len(ui.lines("trade-1", "entry")) == 1                                # not on the index
    ui.wait(900)
    ui.click("stepBack")
    ui.click("confirmYes") if ui.shows("confirmYes") else None
    ui.settle()
    assert ui.js(CHARTS) == ["made_up:EURUSD 240", "indices:^SPX D"]            # also after loading again
    ui.home.closeSession()
    ui.wait(300)
    ui.home.askToOpen("mixed")
    ui.until(lambda: ui.s is not None, what="opened")
    ui.ready()
    assert ui.js(CHARTS) == ["made_up:EURUSD 240", "indices:^SPX D"]


def test_an_indicator_of_your_own(ui, monkeypatch):
    from fxtreplay.qt import home

    opened = []
    monkeypatch.setattr(home.QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()))
    assert ui.home.newIndicator("Two lines") == ""
    file = Path(opened[0])
    ui.ready()
    ui.js("(fxtWorkspace.cells()[0].chart.addNativeIndicator('fxt.two-lines', {inputs: {fast: 9}}), 0)")
    held = "[...fxtIndicators].filter(i => i.spec.id === 'two-lines' && i.held && !i.busy).map(i => [i.inputs.fast, i.held.rows.size])"
    ui.until(lambda: ui.js(held), what="its values")
    good = file.read_text()
    file.write_text(good.replace("fast > slow", "fast > slower"))
    QTest.keyClick(ui.shell.window, Qt.Key.Key_F5)
    ui.wait(300)
    assert "last working version stays" in ui.said[-1] and "slower" in ui.said[-1]
    ui.ready()
    ui.until(lambda: ui.js(held), what="it is still there")
    file.write_text(good.replace("Field(20", "Field(33"))
    ui.home.reloadPlugins()
    ui.wait(300)
    ui.ready()
    ui.until(lambda: ui.js(held), what="the new version")
    assert ui.js(held)[0][0] == 9 and "Two lines" in ui.said[-1]                 # with the settings it had
    file.unlink()
    ui.home.reloadPlugins()                                                      # gone: its settings wait for it
    ui.wait(300)
    ui.ready()
    assert ui.js(held) == []
    ui.js("(fxtWorkspace.cells()[1].chart.addNativeIndicator('fxt.sma'), 0)")
    ui.wait(1200)
    file.write_text(good)
    ui.home.reloadPlugins()
    ui.wait(300)
    ui.ready()
    ui.until(lambda: ui.js(held), what="back")
    assert ui.js(held)[0][0] == 9


def test_changing_the_reference_symbols(ui):
    ui.home.closeSession()
    ui.wait(300)
    ui.click("symbols-mixed")
    ui.type("symbolSearch", "volat")
    ui.click("found0")
    ui.click("saveSymbols")
    ui.until(lambda: ui.s is not None, what="opened")
    ui.ready()
    assert "indices:^VIX" in ui.s._session.feed.instruments
    assert ui.home.changeSymbols("mixed", []) == ""                              # its chart gets another symbol
    ui.until(lambda: ui.s is not None, what="opened")
    ui.ready()
    assert ui.js(CHARTS)[1].startswith("made_up:EURUSD")


def test_choosing_a_symbol_of_another_source(ui, monkeypatch, tmp_path):
    """From the chart's own symbol search, while the replay goes on; what can't be had is told."""
    s, hold = ui.s, tmp_path / "hold"
    s.problem.connect(ui.said.append)
    assert ui.home.saveSource("", "Yahoo: mine", "toy", "{}") == ""
    ui.home.reloadPlugins()                                                      # asks the sources again
    ui.ready()
    ui.until(lambda: "yahoo-mine:^VIX" in s.charts.service.offered, what="the list")
    ui.js("(fxtWorkspace.symbolPicker.open('VIX'), 0)")
    ui.wait(400)
    rows = "[...document.querySelectorAll('.vela-sp-row')]"
    names = ui.js(rows + ".map(r => getComputedStyle(r.querySelector('.vela-sp-badge'), '::after').content)")
    assert '"Yahoo: mine"' in names
    hold.touch()
    monkeypatch.setenv("TOY_HOLD", str(hold))
    picked = f"([...document.querySelectorAll('.vela-sp-row')][{names.index(chr(34) + 'Yahoo: mine' + chr(34))}].click(), 0)"
    before = ui.js("[fxtWorkspace.active.symbol, fxtWorkspace.active.timeframe]")
    ui.js(picked)
    ui.until(lambda: s.ticket.view["symbol"] == "^VIX" and s.ticket.view["tradable"] is False, what="the chart asks")
    clock = s._session.feed.cursor
    ui.click("stepForward")
    assert s._session.feed.cursor > clock
    hold.unlink()
    ui.until(lambda: "yahoo-mine:^VIX" in s._session.feed.instruments and not s.fetching, what="it came")
    ui.until(lambda: ("yahoo-mine:^VIX", "1D") in s.charts.service.watched, what="it is drawn")
    assert not s.ticket.view["coming"] and "Yahoo: mine" in [x["text"] for x in ui.home.currentSources]
    assert [u.symbols for u in s._session.file.spec.references if u.source.id == "yahoo-mine"] == [["^VIX"]]

    def refuse(*_):
        raise SourceError("They want money for it.")
    monkeypatch.setattr(type(ui.home._app), "fetch", refuse)
    ui.js("(fxtWorkspace.active.setSymbol('yahoo_mine:^SPX'), 0)")
    ui.until(lambda: "They want money" in ui.said[-1], what="the reason")
    assert ui.shell.messages.items[-1].level == "warning" and s.ticket.view["coming"]
    ui.js(f"(fxtWorkspace.active.setSymbol('{before[0]}'), fxtWorkspace.active.setTimeframe('{before[1]}'), 0)")
    ui.until(lambda: not s.ticket.view["coming"], what="back")
    ui.home.removeSource("yahoo-mine")


def test_a_session_of_the_first_version(ui):
    ui.home.closeSession()
    ui.wait(300)
    shutil.copy(Path(__file__).with_name("first-version.fxr"), ui.home._app.sessions.path)
    ui.home.saveSource("made-up", "fxt:synthetic", "synthetic", "{}")
    ui.home.askToOpen("first-version")
    ui.ready()
    assert ui.js(CHARTS) == ["made_up:GBPUSD 240", "made_up:USDJPY 15"]
    assert len(ui.lines(f"trade-{ui.s.openIds[0]}", "entry")) == 1


def test_no_warnings(ui):
    ui.home.closeSession()
    ui.wait(400)
    assert [t for t in ui.printed if ".qml" in t and "crosshair sync" not in t or "Error" in t] == []


def test_the_form_of_a_new_session(ui):
    """What to trade is searched, and a broker without prices asks for them."""
    ui.home.closeSession()
    ui.wait(300)
    ui.click("newSession")
    assert not ui.shows("pricesFrom")
    ui.click("browseSymbols")
    assert ui.shows("found5")
    ui.click("browseSymbols")
    ui.type("sessionName", "Chosen")
    ui.type("symbolSearch", "eujpy")                                             # EURJPY
    ui.click("found0")
    assert not ui.shows("found0")
    ui.click("createSession")
    ui.until(lambda: ui.s is not None, what="opened")
    ui.ready()
    assert ui.s._session.data.tradable == {"made-up:EURJPY", "made-up:EURUSD", "made-up:USDJPY"}
    assert ui.js(CHARTS)[0].startswith("made_up:EURJPY")


def test_a_gold_trade(ui, monkeypatch):
    from fxtreplay.sources.synthetic import Synthetic
    real = Synthetic.symbols
    gold = {"base": "XAU", "quote": "USD", "market": "metals", "digits": 3}
    monkeypatch.setattr(Synthetic, "symbols", lambda self: [replace(s, **gold) if s.symbol == "USDJPY" else s for s in real(self)])
    ui.home.closeSession()
    ui.wait(300)
    made = {"name": "Gold", "source": "made-up", "start": "2025-03-03", "end": "2025-03-28", "history_days": 30, "rows": 1,
            "cols": 1, "account": {}, "charts": [{"symbol": "made-up:USDJPY", "timeframe": "60"}]}
    assert ui.home.createSession(json.dumps(made)) == ""
    ui.ready()
    ui.click("stopAdd")
    ui.click("trailAdd")
    v = ui.s.ticket.view
    assert (v["sizeText"], v["unitName"], v["distanceName"]) == ("0.1 lots", "oz", "USD") and 0 < float(v["trail"]) < 50
    ui.type("sizeField", "0.025")
    assert ui.s.ticket.view["sizeText"] == "0.02 lots"             # whole ounces
    ui.type("sizeField", "0.5")
    ui.click("placeTrade")
    t, = engine(ui).open_trades
    assert t.units == 50 and ui.s.openTrades[str(t.id)]["distance"].endswith(" USD")


def test_choosing_the_symbol_of_a_trade(ui):
    ui.home.closeSession()
    ui.wait(300)
    made = {"name": "Several", "source": "made-up", "start": "2025-03-03", "end": "2025-03-28", "history_days": 30, "rows": 1,
            "cols": 2, "account": {}, "charts": [{"symbol": f"made-up:{s}", "timeframe": "60"} for s in ("EURUSD", "GBPUSD")]}
    assert ui.home.createSession(json.dumps(made)) == ""
    ui.ready()
    t = ui.s.ticket
    label = lambda: ui.on("ticketSymbol", "return item.displayText + ' ' + item.model[item.currentIndex].note")    # noqa: E731
    pick = lambda name: ui.on("ticketSymbol", f"const i = item.model.findIndex(s => s.name === '{name}');"          # noqa: E731
                                              "item.currentIndex = i; item.activated(i); return 'x'")
    ui.s.charts.activeChart("made-up:EURUSD", "60")
    ui.wait(100)
    assert label() == "Selected chart EURUSD"
    ui.s.charts.activeChart("made-up:GBPUSD", "60")
    ui.wait(100)
    assert label() == "Selected chart GBPUSD" and t.view["symbol"] == "GBPUSD"

    ui.click("ticketSymbol")                                                     # with the mouse
    p = ui.spot("ticketSymbol")
    names = [s["name"] for s in t.symbols]
    assert names[0] == "Selected chart" and names[1:] == sorted(names[1:]) and "USDJPY" in names
    QTest.mouseClick(ui.shell.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p + QPoint(0, 80))
    ui.wait(200)
    assert t.view["symbol"] == names[1] and label().strip() == names[1]
    pick("EURUSD")
    assert label().strip() == "EURUSD" and t.view["symbol"] == "EURUSD"
    ui.click("stopAdd")
    stop = t.view["stop"]
    ui.s.charts.activeChart("made-up:EURUSD", "60")
    ui.s.charts.activeChart("made-up:GBPUSD", "60")                              # looking around changes nothing
    ui.wait(100)
    assert label().strip() == "EURUSD" and t.view["symbol"] == "EURUSD" and t.view["stop"] == stop != ""
    assert len(ui.lines("ticket", "stop")) == 1                                  # on the chart of EURUSD
    ui.click("placeTrade")
    pick("USDJPY")                                                               # on none of the charts
    ui.click("stopAdd")
    ui.click("placeTrade")
    pick("Selected chart")
    assert label() == "Selected chart GBPUSD" and t.view["symbol"] == "GBPUSD"
    ui.click("sellSide")
    ui.click("placeTrade")
    assert [x.symbol for x in engine(ui).open_trades] == ["made-up:EURUSD", "made-up:USDJPY", "made-up:GBPUSD"]
    ui.click("stepForward")
    ui.settle()
    assert engine(ui).open_stats().trades + len(engine(ui).closed_trades) == 3


def test_a_closed_market(ui):
    session = ui.s._session
    friday = 1741384800                                                          # 7 March 2025, 22:00 UTC
    ui.s.charts.activeChart("made-up:EURUSD", "60")
    session.feed.seek(friday + 3600)
    ui.settle()
    problem = ui.s.ticket.view["problem"]
    assert "EURUSD is closed" in problem and "09 Mar" in problem
    trade, = engine(ui).open_trades
    ui.click("placeTrade")
    assert "GBPUSD is closed" in ui.s.closeTrade(trade.id, "0.1", "") and engine(ui).open_trades == [trade]
    ui.click("atPrice")
    assert ui.s.ticket.view["problem"] == ""
    ui.click("placeTrade")
    assert len(engine(ui).orders) == 1
    session.feed.seek(friday + 3 * 86400)
    ui.settle()
    assert ui.s.ticket.view["problem"] == ""


def test_closing_the_session_from_the_menu(ui):
    ui.wait(100)
    assert ui.s is not None
    w = ui.shell.window
    QTest.keyClick(w, Qt.Key.Key_F, Qt.KeyboardModifier.AltModifier)
    ui.wait(200)
    QTest.keyClick(w, Qt.Key.Key_C)
    ui.wait(400)
    assert ui.s is None and ui.shows("newSession")
