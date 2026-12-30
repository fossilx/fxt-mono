"""Commands, history, rewinding, and the account."""

import json

import pytest
from helpers import ALL, EURGBP, EURUSD, MIN, Market, flat

from fxtreplay.trading import (
    KEEP, AccountSpec, EntryType, Event, Instrument, Kind, Quote, Side, TradeEngine, TradingError,
)

BUY, SELL, LIMIT, STOP = Side.BUY, Side.SELL, EntryType.LIMIT, EntryType.STOP


# ---- what is refused


@pytest.mark.parametrize("make, message", [
    (lambda e: e.open_trade("EURUSD", BUY, 0), "whole number"),
    (lambda e: e.open_trade("EURUSD", BUY, 1.5), "whole number"),
    (lambda e: e.open_trade("NOPE", BUY, 1), "no symbol"),
    (lambda e: e.open_trade("GBPUSD", BUY, 1), "no price"),
    (lambda e: e.open_trade("EURUSD", BUY, 1, stop=1.1000), "stop must be below"),
    (lambda e: e.open_trade("EURUSD", SELL, 1, stop=1.1000), "stop must be above"),
    (lambda e: e.open_trade("EURUSD", BUY, 1, target=1.0990), "target must be above"),
    (lambda e: e.open_trade("EURUSD", BUY, 1, trail=0), "trailing distance"),
    (lambda e: e.place_order("EURUSD", BUY, LIMIT, 1, 1.1002), "buy limit order must be below"),
    (lambda e: e.place_order("EURUSD", SELL, LIMIT, 1, 1.0990), "sell limit order must be above"),
    (lambda e: e.place_order("EURUSD", BUY, STOP, 1, 1.0990), "buy stop order must be above"),
    (lambda e: e.place_order("EURUSD", SELL, STOP, 1, 1.1010), "sell stop order must be below"),
    (lambda e: e.place_order("EURUSD", BUY, LIMIT, 1, 1.0990, stop=1.0995), "below the order's price"),
    (lambda e: e.close_trade(99), "no trade 99"),
    (lambda e: e.cancel_order(99), "no pending order 99"),
])
def test_refusals_leave_no_trace(make, message):
    m = Market()
    with pytest.raises(TradingError, match=message):
        make(m.engine)
    assert m.engine.events == [] and m.engine.balance == 10_000


# ---- changes and their history


def test_a_trades_history():
    m = Market()
    e = m.engine
    order = e.place_order("EURUSD", BUY, LIMIT, 20_000, 1.0990, stop=1.0970, tags=["trend"], note="pullback")
    e.change_order(order.id, price=1.0992, target=1.1050, note="closer")
    m.bar(1.1000, 1.1000, 1.0985, 1.0995)
    [t] = e.open_trades
    e.change_trade(t.id, stop=1.0980, note="less risk")
    assert e.change_trade(t.id, stop=1.0980) == e.trade(t.id)                 # no change, no event
    e.close_trade(t.id, 5_000, note="some off")
    e.close_trade(t.id)
    e.add_note(t.id, "should have waited")
    h = e.history(trade=t.id)
    assert [x.kind for x in h] == [Kind.ORDER_PLACED, Kind.ORDER_CHANGED, Kind.TRADE_OPENED, Kind.TRADE_CHANGED,
                                   Kind.TRADE_CLOSED, Kind.TRADE_CLOSED, Kind.NOTE]
    assert h[1].old == {"price": 1.0990, "target": None} and h[1].new == {"price": 1.0992, "target": 1.1050}
    assert h[3].old == {"stop": 1.0970} and h[3].new == {"stop": 1.0980} and h[3].note == "less risk"
    t = e.trade(t.id)
    assert t.tags == ("trend",) and [c.units for c in t.closes] == [5_000, 15_000] and not t.is_open
    with pytest.raises(TradingError, match="already closed"):
        e.close_trade(t.id)


def test_a_note_can_be_written_later():
    m = Market()
    t = m.engine.open_trade("EURUSD", BUY, 1_000, stop=1.0980)
    m.engine.change_trade(t.id, stop=1.0985)
    change = m.engine.events[-1]
    m.engine.set_note(change.seq, "structure low")
    assert m.engine.history(trade=t.id)[-1].note == "structure low"


def test_removing_exits_and_turning_trailing_on_and_off():
    m = Market()
    e = m.engine
    t = e.open_trade("EURUSD", BUY, 1_000, stop=1.0950, target=1.1050)
    assert e.change_trade(t.id, target=None).target is None
    t = e.change_trade(t.id, trail=0.0020)
    assert t.stop == 1.0980 and e.events[-1].old == {"trail": None, "stop": 1.0950}
    assert e.change_trade(t.id, trail=0.0040).stop == 1.0980                  # a wider trail doesn't loosen it
    with pytest.raises(TradingError, match="needs its stop"):
        e.change_trade(t.id, stop=None)
    t = e.change_trade(t.id, trail=None, stop=None, target=KEEP)
    assert t.trail is None and t.stop is None


def test_closing_more_than_is_open():
    m = Market()
    t = m.engine.open_trade("EURUSD", BUY, 1_000)
    with pytest.raises(TradingError, match="Only 1,000"):
        m.engine.close_trade(t.id, 1_001)


# ---- saving, and going back


def busy_session():
    m = Market(account=AccountSpec(commission_per_lot=5))
    e = m.engine
    a = e.open_trade("EURUSD", BUY, 20_000, stop=1.0980, trail=0.0020, note="first")
    m.bar(1.1000, 1.1010, 1.0999, 1.1009)
    e.close_trade(a.id, 5_000)
    e.place_order("EURUSD", BUY, LIMIT, 10_000, 1.1000, target=1.1030, tags=["x"])
    m.bar(1.1009, 1.1011, 1.0997, 1.1005)
    e.set_tags(["a", "b"], trade=a.id)
    m.bar(1.1005, 1.1035, 1.1004, 1.1030)
    m.bar(1.1030, 1.1030, 1.1000, 1.1001)
    return m


def snapshot(e):
    return e.balance, e.orders, e.open_trades, e.closed_trades


def test_events_rebuild_the_session():
    m = busy_session()
    e = m.engine
    stored = json.loads(json.dumps([x.to_json() for x in e.events]))
    again = TradeEngine(e.account, ALL, events=map(Event.from_json, stored), next_id=e.next_id)
    again.rewind(e.now, dict(e.quotes))
    assert snapshot(again) == snapshot(e) and again.events == e.events and len(e.closed_trades) == 2


def test_going_back_undoes_what_came_later():
    m = Market()
    e = m.engine
    a = e.open_trade("EURUSD", BUY, 1_000, stop=1.0980)
    before, then, quotes = snapshot(e), e.now, dict(e.quotes)
    m.bar(1.1000, 1.1005, 1.0995, 1.1000)
    e.change_trade(a.id, stop=1.0990)
    m.bar(1.1000, 1.1000, 1.0985, 1.0990)
    b = e.open_trade("EURUSD", BUY, 2_000)
    warned = e.undone_by(then)
    assert [x.kind for x in warned] == [Kind.TRADE_CHANGED, Kind.TRADE_CLOSED, Kind.TRADE_OPENED]
    assert e.rewind(then, quotes) == warned                                   # returned, so it can be kept
    assert snapshot(e) == before and e.now == then and e.undone_by(then) == []
    assert e.open_trade("EURUSD", BUY, 1).id > b.id                           # ids are never used twice


def test_a_fill_belongs_to_the_end_of_its_bar():
    m = Market()
    e = m.engine
    e.open_trade("EURUSD", BUY, 1_000, stop=1.0990)
    m.bar(1.1000, 1.1000, 1.0985, 1.0990)
    [close] = [x for x in e.events if x.kind is Kind.TRADE_CLOSED]
    assert (close.new["at"], close.time) == (1 * MIN, 2 * MIN)                # drawn in its bar, known after it
    assert e.undone_by(2 * MIN) == [] and e.undone_by(1 * MIN) == [close]


def test_bars_must_come_in_order():
    m = Market()
    with pytest.raises(ValueError, match="outside"):
        m.engine.advance(m.engine.now, [flat(0, 1.1)])
    with pytest.raises(ValueError, match="rewind"):
        m.engine.advance(0, [])


# ---- money


def test_profit_in_other_currencies():
    e = TradeEngine(AccountSpec(), ALL)
    e.advance(MIN, [flat(0, 1.1000), flat(0, 1.2500, "GBPUSD"), flat(0, 0.8800, "EURGBP"),
                    flat(0, 150.00, "USDJPY", 0.02)])
    j = e.open_trade("USDJPY", BUY, 10_000)
    g = e.open_trade("EURGBP", SELL, 10_000)
    e.advance(2 * MIN, [flat(1, 1.1000), flat(1, 1.3000, "GBPUSD"), flat(1, 0.8700, "EURGBP"),
                        flat(1, 151.02, "USDJPY", 0.02)])
    assert e.profit_of(j) == pytest.approx((151.02 - 150.02) * 10_000 / 151.03)
    assert e.profit_of(g) == pytest.approx((0.8800 - 0.8702) * 10_000 * 1.3001)
    pounds = TradeEngine(AccountSpec(currency="GBP"), ALL)
    pounds.quotes.update(e.quotes)
    assert pounds._rates.to_account("JPY") == pytest.approx(1 / 151.03 / 1.3001)          # through USD


def test_a_fixed_rate_when_the_source_lacks_the_pair():
    price = Quote(0.8800, 0.8802)
    e = TradeEngine(AccountSpec(), [EURGBP])
    e.quotes["EURGBP"] = price
    with pytest.raises(TradingError, match="GBP/USD"):
        e.open_trade("EURGBP", BUY, 1_000)
    with pytest.raises(TradingError, match="GBP/USD"):
        e.place_order("EURGBP", BUY, LIMIT, 1_000, 0.87)
    e = TradeEngine(AccountSpec(fixed_rates={"GBP": 1.25, "EUR": 1.10}), [EURGBP])
    e.quotes["EURGBP"] = price
    t = e.open_trade("EURGBP", BUY, 1_000)
    assert e.profit_of(t) == pytest.approx(-0.0002 * 1_000 * 1.25)


def test_commission_is_paid_on_both_sides():
    m = Market(account=AccountSpec(commission_per_lot=5))
    t = m.engine.open_trade("EURUSD", BUY, 100_000)
    assert m.engine.balance == 9_995
    m.engine.close_trade(t.id, 50_000)
    m.engine.close_trade(t.id)
    assert m.engine.balance == pytest.approx(10_000 - 20 - 10)
    assert m.engine.trade(t.id).realized == pytest.approx(-30) and m.engine.closed_stats().commission == 10


def test_size_for_a_risk():
    m = Market()
    units = m.engine.size_for_risk("EURUSD", BUY, 1, stop=1.0982)             # $100 over 20 pips from the ask
    assert units == 50_000
    m.engine.open_trade("EURUSD", BUY, units, stop=1.0982)
    m.bar(1.1000, 1.1000, 1.0980, 1.0981)
    assert m.engine.balance == pytest.approx(9_900)


def test_open_and_closed_stats_are_separate():
    m = Market()
    e = m.engine
    a = e.open_trade("EURUSD", BUY, 10_000)
    m.bar(1.1000, 1.1032, 1.1000, 1.1032)
    e.close_trade(a.id)                                                       # +30
    b = e.open_trade("EURUSD", BUY, 10_000)                                   # 1.1034
    m.bar(1.1032, 1.1032, 1.1014, 1.1014)
    e.close_trade(b.id)                                                       # -20
    c = e.open_trade("EURUSD", BUY, 20_000, stop=1.0994)                      # 1.1016
    e.open_trade("EURUSD", BUY, 10_000)
    m.bar(1.1014, 1.1036, 1.1014, 1.1036)
    e.close_trade(c.id, 5_000)                                                # half-way: still an open trade

    done = e.closed_stats()
    assert (done.trades, done.wins, done.losses, done.win_rate) == (2, 1, 1, 0.5)
    assert (done.profit, done.average_win, done.average_loss) == pytest.approx((10, 30, -20))
    assert (done.profit_factor, done.largest_drawdown, done.expectancy) == pytest.approx((1.5, 20, 5))

    now = e.open_stats()
    assert (now.trades, now.without_stop) == (2, 1)
    assert (now.balance, now.realized) == pytest.approx((10_020, 10))
    assert now.profit == pytest.approx(15_000 * 0.0020 + 10_000 * 0.0020)
    assert now.equity == pytest.approx(10_070)
    assert now.used_margin == pytest.approx(25_000 * 1.1037 / 50)
    assert now.free_margin == pytest.approx(now.equity - now.used_margin)
    assert now.margin_level == pytest.approx(100 * now.equity / now.used_margin)
    assert now.risk == pytest.approx(15_000 * (1.1036 - 1.0994))


def test_stats_without_trades():
    e = Market().engine
    assert e.closed_stats().win_rate is None and e.open_stats().margin_level is None
    assert e.open_stats().equity == 10_000


def test_an_instruments_own_leverage():
    e = TradeEngine(AccountSpec(), [Instrument("USDMXN", "USD", "MXN", leverage=20)])
    e.quotes["USDMXN"] = Quote(17.0, 17.01)
    e.open_trade("USDMXN", BUY, 10_000)
    assert e.open_stats().used_margin == 500


def test_r_multiple():
    from fxtreplay.trading import Close, Reason, Trade, r_multiple

    closes = (Close(1, 50, 1.02, Reason.USER, 1, 0), Close(2, 50, 0.99, Reason.STOP, -0.5, 0))
    t = Trade(1, "EURUSD", Side.BUY, 100, 1.0, 0, stop=0.995, closes=closes)
    assert r_multiple(t, 0.99) == pytest.approx(0.5)              # +2 R on one half, -1 R on the other
    assert r_multiple(t, None) is None and r_multiple(t, 1.01) is None
