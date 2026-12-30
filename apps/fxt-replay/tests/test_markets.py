"""Sizes, money and margin in the different markets."""

import pytest

from fxtreplay.trading import METALS, AccountSpec, Instrument, Quote, Side, TradeEngine, TradingError, missing_rates

GOLD = Instrument("XAU/USD", "XAU", "USD", 3, market=METALS)
GOLD_EUR = Instrument("XAU/EUR", "XAU", "EUR", 3, market=METALS)
SILVER = Instrument("XAG/USD", "XAG", "USD", 3, market=METALS)
EURUSD = Instrument("EURUSD", "EUR", "USD")
QUOTES = {"XAU/USD": Quote(1999.8, 2000.2), "XAU/EUR": Quote(1599.9, 1600.1), "XAG/USD": Quote(24.99, 25.01),
          "EURUSD": Quote(1.25, 1.25)}


@pytest.fixture
def engine():
    e = TradeEngine(AccountSpec(commission_per_lot=5, leverage=20), [GOLD, GOLD_EUR, SILVER, EURUSD])
    e.rewind(0, QUOTES)
    return e


def test_lots():
    assert (GOLD.lot_size, SILVER.lot_size, EURUSD.lot_size) == (100, 5000, 100_000)
    assert Instrument("XAU/USD", "XAU", "USD", market=METALS, lot=10).lot_size == 10      # a broker's own
    assert (GOLD.pip, GOLD.distance_name, EURUSD.pip, EURUSD.distance_name) == (1, "USD", 0.0001, "pips")


def test_a_gold_trade(engine):
    t = engine.open_trade("XAU/USD", Side.BUY, 50, stop=1990.2)
    s = engine.open_stats()
    assert t.commission == 2.5
    assert s.profit == pytest.approx(-0.4 * 50)                          # the spread
    assert s.used_margin == pytest.approx(50 * 2000 / 20)
    assert s.risk == pytest.approx((1999.8 - 1990.2) * 50)
    assert engine.size_for_risk("XAU/USD", Side.BUY, 1, 1990.2) == 9     # 1% of 9997.50 at 10 USD an ounce


def test_a_price_in_another_currency(engine):
    engine.open_trade("XAU/EUR", Side.SELL, 10)
    s = engine.open_stats()
    assert s.profit == pytest.approx(-0.2 * 10 * 1.25) and s.used_margin == pytest.approx(10 * 1600 * 1.25 / 20)


def test_only_currency_pairs_convert():
    assert missing_rates([GOLD], "USD") == []                            # nobody needs to convert ounces
    assert missing_rates([GOLD, GOLD_EUR], "USD") == ["EUR"]             # two gold prices don't make a rate
    e = TradeEngine(AccountSpec(), [GOLD, GOLD_EUR])
    e.rewind(0, QUOTES)
    with pytest.raises(TradingError, match="EUR/USD"):
        e.open_trade("XAU/EUR", Side.BUY, 1)
