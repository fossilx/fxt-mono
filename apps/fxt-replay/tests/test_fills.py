"""The fill rules in SPEC.md, section 4. Bars are bid prices; the ask is 2 pips above."""

import pytest
from helpers import MIN, Market, ticks_of

from fxtreplay.trading import EntryType, Kind, Reason, Side

BUY, SELL, LIMIT, STOP = Side.BUY, Side.SELL, EntryType.LIMIT, EntryType.STOP


def only(m):
    """The one trade there is: (price it closed at, why, ambiguous), or None while it's open."""
    trades = m.engine.closed_trades + m.engine.open_trades
    assert len(trades) == 1
    t = trades[0]
    return (t.closes[0].price, t.closes[0].reason, t.ambiguous) if t.closes else None


# ---- rule 1: the side of the spread


def test_market_orders_pay_the_spread():
    m = Market()
    buy = m.engine.open_trade("EURUSD", BUY, 10_000)
    assert buy.price == 1.1002
    assert m.engine.close_trade(buy.id).closes[0].price == 1.1000
    sell = m.engine.open_trade("EURUSD", SELL, 10_000)
    assert sell.price == 1.1000
    assert m.engine.close_trade(sell.id).closes[0].price == 1.1002
    assert m.engine.balance == pytest.approx(10_000 - 2 - 2)


def test_a_sells_exits_are_triggered_by_the_ask():
    m = Market()
    m.engine.open_trade("EURUSD", SELL, 10_000, stop=1.1010, target=1.0990)
    m.bar(1.1000, 1.1007, 1.0989, 1.1000)               # ask 1.1009 to 1.0991: neither
    assert only(m) is None
    m.bar(1.1000, 1.1008, 1.0995, 1.1000)               # ask 1.1010
    assert only(m) == (1.1010, Reason.STOP, False)


# ---- rules 2 and 3: exits at their price, or at the open after a gap


@pytest.mark.parametrize("prices, expected", [
    ((1.1000, 1.1005, 1.0985, 1.0995), (1.0990, Reason.STOP, False)),
    ((1.1000, 1.1020, 1.0995, 1.1005), (1.1015, Reason.TARGET, False)),
    ((1.1000, 1.1015, 1.0991, 1.1005), (1.1015, Reason.TARGET, False)),      # exactly touched
    ((1.1000, 1.1014, 1.0991, 1.1005), None),
    ((1.0980, 1.1005, 1.0975, 1.0995), (1.0980, Reason.STOP, False)),        # gap: worse
    ((1.1030, 1.1040, 1.1005, 1.1020), (1.1030, Reason.TARGET, False)),      # gap: better
    ((1.0980, 1.1040, 1.0975, 1.0995), (1.0980, Reason.STOP, False)),        # the open settles it
    ((1.1030, 1.1040, 1.0975, 1.0995), (1.1030, Reason.TARGET, False)),
    ((1.1000, 1.1020, 1.0985, 1.1005), (1.0990, Reason.STOP, True)),         # both: assume the stop
])
def test_exits_of_a_buy(prices, expected):
    m = Market()
    m.engine.open_trade("EURUSD", BUY, 10_000, stop=1.0990, target=1.1015)
    m.bar(*prices)
    assert only(m) == expected


@pytest.mark.parametrize("side, type, level, prices, fill", [
    (BUY, LIMIT, 1.0990, (1.1000, 1.1005, 1.0989, 1.1000), None),            # ask only reached 1.0991
    (BUY, LIMIT, 1.0990, (1.1000, 1.1005, 1.0988, 1.1000), 1.0990),
    (BUY, LIMIT, 1.0990, (1.0980, 1.1005, 1.0970, 1.1000), 1.0982),          # gap: better
    (BUY, STOP, 1.1010, (1.1000, 1.1007, 1.0995, 1.1000), None),
    (BUY, STOP, 1.1010, (1.1000, 1.1008, 1.0995, 1.1000), 1.1010),
    (BUY, STOP, 1.1010, (1.1020, 1.1025, 1.0995, 1.1000), 1.1022),           # gap: worse
    (SELL, LIMIT, 1.1010, (1.1000, 1.1010, 1.0995, 1.1000), 1.1010),
    (SELL, LIMIT, 1.1010, (1.1020, 1.1025, 1.0995, 1.1000), 1.1020),
    (SELL, STOP, 1.0990, (1.1000, 1.1005, 1.0990, 1.1000), 1.0990),
    (SELL, STOP, 1.0990, (1.0980, 1.1005, 1.0970, 1.1000), 1.0980),
])
def test_entries(side, type, level, prices, fill):
    m = Market()
    order = m.engine.place_order("EURUSD", side, type, 10_000, level)
    m.bar(*prices)
    if fill is None:
        assert m.engine.orders == [order] and not m.engine.open_trades
    else:
        [trade] = m.engine.open_trades
        assert (trade.price, trade.order, trade.ambiguous) == (fill, order.id, False) and not m.engine.orders


# ---- an entry and an exit in the same bar


@pytest.mark.parametrize("type, level, prices, expected", [
    # A limit comes on the way down: a lower stop is after it, a higher target may be before it.
    (LIMIT, 1.0990, (1.1000, 1.1005, 1.0975, 1.0985), (1.0980, Reason.STOP, False)),
    (LIMIT, 1.0990, (1.1000, 1.1012, 1.0985, 1.1000), None),
    (LIMIT, 1.0990, (1.1000, 1.1012, 1.0985, 1.1011), (1.1010, Reason.TARGET, False)),   # it closed beyond it
    (LIMIT, 1.0990, (1.1000, 1.1012, 1.0975, 1.1000), (1.0980, Reason.STOP, True)),
    # A stop entry comes on the way up: a higher target is after it, a lower stop may be before it.
    (STOP, 1.1005, (1.1000, 1.1012, 1.0995, 1.1000), (1.1010, Reason.TARGET, False)),
    (STOP, 1.1005, (1.1000, 1.1006, 1.0978, 1.1000), (1.0980, Reason.STOP, True)),
    (STOP, 1.1005, (1.1000, 1.1006, 1.0978, 1.0979), (1.0980, Reason.STOP, False)),
])
def test_entry_and_exit_in_one_bar(type, level, prices, expected):
    m = Market()
    m.engine.place_order("EURUSD", BUY, type, 10_000, level, stop=1.0980, target=1.1010)
    m.bar(*prices)
    assert only(m) == expected
    if expected is None:
        assert m.engine.open_trades[0].ambiguous           # the target may have been reached


def test_an_order_that_fills_past_its_own_stop():
    m = Market()
    m.engine.place_order("EURUSD", BUY, LIMIT, 10_000, 1.0990, stop=1.0980)
    m.bar(1.0970, 1.0990, 1.0965, 1.0985)                  # opened below both
    assert only(m) == (1.0970, Reason.STOP, False)         # what the market paid, not the stop's 1.0980


# ---- rule 4: ticks decide


@pytest.mark.parametrize("bids, expected", [
    ((1.1000, 1.1020, 1.0985, 1.1005), (1.1015, Reason.TARGET, False)),
    ((1.1000, 1.0985, 1.1020, 1.1005), (1.0990, Reason.STOP, False)),
])
def test_ticks_settle_a_bar_that_reaches_both(bids, expected):
    asked = []

    def load(symbol, start, end):
        asked.append((symbol, start, end))
        return ticks_of(start // MIN, *bids)

    m = Market(ticks=load)
    m.engine.open_trade("EURUSD", BUY, 10_000, stop=1.0990, target=1.1015)
    m.bar(1.1000, 1.1005, 1.0995, 1.1000)
    assert asked == []                                     # nothing to settle, so none are read
    m.bar(1.1000, 1.1020, 1.0985, 1.1005)
    assert only(m) == expected and asked == [("EURUSD", 2 * MIN, 3 * MIN)]
    close = m.engine.closed_trades[0].closes[0]
    assert close.at == 2 * MIN + 100                       # the tick's own time


def test_a_source_without_ticks_for_the_bar_falls_back():
    m = Market(ticks=lambda *_: None)
    m.engine.open_trade("EURUSD", BUY, 10_000, stop=1.0990, target=1.1015)
    m.bar(1.1000, 1.1020, 1.0985, 1.1005)
    assert only(m) == (1.0990, Reason.STOP, True)


# ---- rule 5: trailing stops


def test_a_trailing_stop_follows_and_never_goes_back():
    m = Market()
    t = m.engine.open_trade("EURUSD", BUY, 10_000, trail=0.0020)
    assert t.stop == 1.0980
    m.bar(1.1000, 1.1010, 1.0999, 1.1009)
    m.bar(1.1009, 1.1009, 1.0995, 1.0996)
    assert m.engine.trade(t.id).stop == 1.0990
    m.bar(1.0996, 1.0997, 1.0989, 1.0995)
    assert only(m) == (1.0990, Reason.STOP, False)


def test_a_sells_trailing_stop():
    m = Market()
    t = m.engine.open_trade("EURUSD", SELL, 10_000, trail=0.0020)
    assert t.stop == 1.1022
    m.bar(1.1000, 1.1000, 1.0990, 1.0991)
    assert m.engine.trade(t.id).stop == 1.1012             # ask low 1.0992


def test_a_bar_cannot_hit_the_stop_it_moved_itself():
    m = Market()
    t = m.engine.open_trade("EURUSD", BUY, 10_000, trail=0.0010)       # stop 1.0990
    m.bar(1.1000, 1.1020, 1.0995, 1.1015)                              # to 1.1010; the low may be from before
    t = m.engine.trade(t.id)
    assert t.is_open and t.stop == 1.1010 and t.ambiguous


def test_a_trailing_stop_passed_on_the_way_to_the_close():
    m = Market()
    m.engine.open_trade("EURUSD", BUY, 10_000, trail=0.0010)
    m.bar(1.1000, 1.1020, 1.0995, 1.1005)                              # high - 10 pips is above the close
    assert only(m) == (1.1005, Reason.STOP, True)


def test_ticks_settle_a_trailing_stop():
    m = Market(ticks=lambda s, start, end: ticks_of(start // MIN, 1.1000, 1.1020, 1.0995, 1.1005))
    m.engine.open_trade("EURUSD", BUY, 10_000, trail=0.0010)
    m.bar(1.1000, 1.1020, 1.0995, 1.1005)
    assert only(m) == (1.1010, Reason.STOP, False)
    assert [e.new["stop"] for e in m.engine.events if e.kind is Kind.TRADE_TRAILED] == [1.1010]


def test_a_trailing_order_uses_only_prices_after_it_filled():
    m = Market()
    m.engine.place_order("EURUSD", BUY, LIMIT, 10_000, 1.0990, trail=0.0010)
    m.bar(1.1000, 1.1030, 1.0986, 1.0991)
    [t] = m.engine.open_trades
    assert (t.price, t.stop) == (1.0990, 1.0981)           # from the close (1.0991), not from 1.1030


# ---- opposite directions


def test_opposite_trades_are_refused_but_hedging_orders_are_not():
    m = Market()
    t = m.engine.open_trade("EURUSD", BUY, 10_000)
    with pytest.raises(ValueError, match="other direction"):
        m.engine.open_trade("EURUSD", SELL, 10_000)
    order = m.engine.place_order("EURUSD", SELL, STOP, 10_000, 1.0990)
    m.bar(1.1000, 1.1000, 1.0985, 1.0990)
    assert [x.id for x in m.engine.open_trades] == [t.id] and not m.engine.orders
    [e] = [e for e in m.engine.events if e.kind is Kind.ORDER_CANCELLED]
    assert e.order == order.id and e.new == {"reason": "opposite trade"}


def test_a_breakout_pair_fills_only_the_first_side():
    m = Market()
    m.engine.place_order("EURUSD", BUY, STOP, 10_000, 1.1010)
    m.engine.place_order("EURUSD", SELL, STOP, 10_000, 1.0995)
    m.bar(1.1000, 1.1015, 1.0990, 1.1000)                  # both: the nearer one is assumed to be first
    [t] = m.engine.open_trades
    assert t.side is SELL and t.ambiguous and not m.engine.orders


def test_a_stop_and_reverse():
    m = Market()
    m.engine.open_trade("EURUSD", BUY, 10_000, stop=1.0990)
    m.engine.place_order("EURUSD", SELL, STOP, 10_000, 1.0990)
    m.bar(1.1000, 1.1000, 1.0985, 1.0987)
    assert m.engine.closed_trades[0].closes[0].price == 1.0990
    assert m.engine.open_trades[0].side is SELL and m.engine.open_trades[0].price == 1.0990
