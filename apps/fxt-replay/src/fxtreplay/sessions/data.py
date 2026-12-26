"""A source seen through a session: only its time range, each symbol read once, when it is first needed."""

from __future__ import annotations

import numpy as np

from fxtcharts import Bars
from fxtcharts import Instrument as ChartInstrument

from ..sources import QuoteBars, Source, SourceError, SymbolInfo
from ..trading import Instrument, PriceBar, Quote, Range
from .spec import SessionSpec

DAY = 86_400
_BEFORE = 10 * DAY                    # enough to have a price at replay-start, even after holidays


class SessionData:
    """The BarSource for the charts' feed, and the bids and asks for the trade engine."""

    def __init__(self, source: Source, spec: SessionSpec):
        self.name = source.name
        self.resolution = source.resolution
        self.source = source
        self._start, self._end = spec.start, spec.end
        self._from = spec.start - max(spec.history_days * DAY, _BEFORE)
        years = {y for y in range(_year(spec.start), _year(spec.end - 1) + 1)}
        found = {s.symbol: s for s in source.symbols() if years & set(s.years)}
        wanted = [c.symbol for c in spec.charts]
        if missing := [s for s in dict.fromkeys(wanted) if s not in found]:
            raise SourceError(f"{source.name} has no {', '.join(missing)} for this session's dates.")
        # The first symbol's bars tell the feed when the market is open, so let it be one that is used.
        self.symbols: dict[str, SymbolInfo] = {s: found[s] for s in dict.fromkeys([*wanted, *found])}
        self._candles: dict[str, Bars] = {}
        self._quotes: dict[str, QuoteBars] = {}

    # ---- for the charts

    def instruments(self) -> list[ChartInstrument]:
        return [ChartInstrument(s.symbol, s.description, s.digits) for s in self.symbols.values()]

    def bars(self, symbol: str) -> Bars:
        if symbol not in self._candles:
            bars = self.source.candles(symbol, self._from, self._end - self.resolution + 1)
            if not len(bars) or bars.time[-1] < self._start:
                raise SourceError(f"{self.name} has no {symbol} prices for this session's dates.")
            self._candles[symbol] = bars
        return self._candles[symbol]

    # ---- for the trade engine

    def trading_instruments(self) -> list[Instrument]:
        return [Instrument(s.symbol, s.base, s.quote, s.digits) for s in self.symbols.values()]

    def _load(self, symbol: str) -> QuoteBars:
        if symbol not in self._quotes:
            self._quotes[symbol] = self.source.quotes(symbol, self._start - _BEFORE, self._end - self.resolution + 1)
        return self._quotes[symbol]

    def _finished(self, q: QuoteBars, clock: int) -> int:
        """How many bars are complete at `clock` (seconds)."""
        return int(np.searchsorted(q.time, clock - self.resolution, side="right"))

    def quote(self, symbol: str, clock: int) -> Quote | None:
        """The last price known at `clock`."""
        q = self._load(symbol)
        n = self._finished(q, clock)
        return Quote(float(q.bid.close[n - 1]), float(q.ask.close[n - 1])) if n else None

    def finished(self, symbol: str, after: int, clock: int, *, last_only: bool = False) -> list[PriceBar]:
        """The bars completed after `after` and up to `clock`, or just the newest of them."""
        q = self._load(symbol)
        i, j = self._finished(q, after), self._finished(q, clock)
        if last_only:
            i = max(i, j - 1)
        times = (q.time[i:j] * 1000).tolist()
        bids, asks = (zip(*(p[i:j].tolist() for p in side)) for side in (q.bid, q.ask))
        length = self.resolution * 1000
        return [PriceBar(symbol, t, t + length, Range(*b), Range(*a)) for t, b, a in zip(times, bids, asks)]


def _year(seconds: int) -> int:
    return int(np.datetime64(seconds, "s").astype("datetime64[Y]").astype(int)) + 1970
