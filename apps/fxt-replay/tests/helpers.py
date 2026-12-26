from fxtreplay.trading import AccountSpec, Instrument, PriceBar, Range, Tick, TradeEngine

MIN = 60_000
SPREAD = 0.0002
EURUSD = Instrument("EURUSD", "EUR", "USD")
GBPUSD = Instrument("GBPUSD", "GBP", "USD")
USDJPY = Instrument("USDJPY", "USD", "JPY", digits=3)
EURGBP = Instrument("EURGBP", "EUR", "GBP")
ALL = [EURUSD, GBPUSD, USDJPY, EURGBP]


def bar(n, o, h, l, c, symbol="EURUSD", spread=SPREAD):
    """The bar of minute `n`, given in bid prices."""
    ask = Range(*(round(x + spread, 6) for x in (o, h, l, c)))
    return PriceBar(symbol, n * MIN, (n + 1) * MIN, Range(o, h, l, c), ask)


def flat(n, price, symbol="EURUSD", spread=SPREAD):
    return bar(n, price, price, price, price, symbol, spread)


def ticks_of(n, *bids, spread=SPREAD):
    return [Tick(n * MIN + i * 100, b, round(b + spread, 6)) for i, b in enumerate(bids)]


class Market:
    """An engine and a minute counter: `m.bar(open, high, low, close)` plays the next minute."""

    def __init__(self, start=1.1000, account=None, ticks=None):
        self.engine = TradeEngine(account or AccountSpec(), ALL, ticks=ticks)
        self.n = 0
        self.bar(start, start, start, start)

    def bar(self, o, h, l, c):
        b = bar(self.n, o, h, l, c)
        self.n += 1
        return self.engine.advance(b.end, [b])
