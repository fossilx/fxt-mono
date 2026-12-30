"""A broker that has no prices of its own, with another source's prices."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from fxtcharts import Bars

from ..trading import Tick
from .base import ChartData, QuoteBars, Report, Source, SourceError, SymbolInfo, TickData, TradePrices, Wanted


def needs_prices(source: Source) -> bool:
    """Whether it says what can be traded, but not at what price."""
    return not isinstance(source, TradePrices) and any(s.tradable for s in source.symbols())


def _key(s: SymbolInfo) -> str:
    """EURUSD for "EUR/USD", "EURUSD.pro" and the like."""
    return (s.base + s.quote or "".join(c for c in s.symbol if c.isalnum())).upper()


class WithBroker(Source):
    """The price source, with the broker's symbols as the ones to trade, on the broker's terms."""

    def __init__(self, broker: Source, prices: Source):
        if not isinstance(prices, TradePrices):
            raise SourceError(f"{prices.name} has no prices to trade at.")
        self.name = prices.name
        self.downloads = prices.downloads
        self._broker, self._prices = broker, prices

    def symbols(self) -> list[SymbolInfo]:
        terms = {_key(s): s for s in self._broker.symbols() if s.tradable}
        out = []
        for s in self._prices.symbols():
            key = _key(s) if s.base else "".join(c for c in s.symbol if c.isalnum()).upper()
            t = terms.get(key)
            out.append(replace(s, tradable=False) if t is None else
                       replace(s, tradable=True, base=t.base, quote=t.quote, market=t.market, lot=t.lot, leverage=t.leverage))
        return out

    def prepare(self, wanted: Sequence[Wanted], report: Report) -> None:
        self._prices.prepare(wanted, report)

    def quotes(self, symbol: str, start: int, end: int) -> QuoteBars:
        return self._prices.quotes(symbol, start, end)

    def candles(self, symbol: str, start: int, end: int) -> Bars:
        if not isinstance(self._prices, ChartData):
            raise SourceError(f"{self.name} has no prices for charts.")
        return self._prices.candles(symbol, start, end)

    def ticks(self, symbol: str, start: int, end: int) -> Sequence[Tick] | None:
        return self._prices.ticks(symbol, start, end) if isinstance(self._prices, TickData) else None
