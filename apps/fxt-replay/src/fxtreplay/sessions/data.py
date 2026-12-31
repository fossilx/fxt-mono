"""A session's sources seen as one: only its time range, each symbol read once, when it is first needed.

Symbols go by their id here, "lake:EURUSD": the short name of the source and the symbol in it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from fxtcharts import Bars
from fxtcharts import Instrument as ChartInstrument

from ..sources import ChartData, QuoteBars, Source, SourceConfig, SourceError, SymbolInfo, TickData, TradePrices, Wanted
from ..trading import Instrument, PriceBar, Quote, Range, Tick
from .spec import SessionSpec, symbol_id

DAY = 86_400
_BEFORE = 10 * DAY                    # enough to have a price at replay-start, even after holidays
_CLOSED = 30 * 60                     # seconds without prices that mean a closed market, not a quiet one
_NOTHING = Bars(np.empty(0, np.int64), *(np.empty(0) for _ in range(5)))


def range_of(spec: SessionSpec) -> tuple[int, int]:
    """The first and last moment a session shows anything of."""
    return spec.start - max(spec.history_days * DAY, _BEFORE), spec.end


def wanted(spec: SessionSpec) -> dict[str, list[Wanted]]:
    """What the session needs of every source that has a list of symbols, by the source's id."""
    start, end = range_of(spec)
    return {use.source.id: [Wanted(s, start, end) for s in use.symbols]
            for use in spec.uses if use.symbols is not None}


@dataclass(frozen=True, slots=True)
class Addition:
    """Symbols of one source, with their bars, that join a session that is open."""

    source: SourceConfig
    opened: Source
    symbols: list[tuple[SymbolInfo, Bars]]
    tradable: bool                    # or only for reference


def read_candles(source: Source, info: SymbolInfo, start: int, end: int, first: int) -> Bars:
    """From `first` to `end`; raises SourceError if there are none after `start`."""
    if not isinstance(source, ChartData):
        raise SourceError(f"{source.name} has no prices for charts.")
    bars = source.candles(info.symbol, first, end - info.resolution + 1)
    if not len(bars) or bars.time[-1] < start:
        raise SourceError(f"{source.name} has no {info.symbol} prices for this session's dates.")
    return bars


def chart_instrument(source_name: str, id: str, s: SymbolInfo) -> ChartInstrument:
    return ChartInstrument(s.symbol, s.description, s.digits, s.kind, id.partition(":")[0], source_name, s.resolution,
                           s.timezone, s.hours)


class SessionData:
    """The BarSource for the charts' feed, and the bids and asks for the trade engine."""

    def __init__(self, spec: SessionSpec, sources: Mapping[str, Source]):
        """`sources` by id. Without its trading source a session can't open; a reference may be missing."""
        self.name = spec.name
        self.sources = dict(sources)
        self._names = {use.source.id: use.source.name for use in spec.uses}
        self.problems: list[str] = []                       # with references; the session does without them
        self._start, self._end = spec.start, spec.end
        self._from = range_of(spec)[0]
        self._trading = spec.trading.source.id
        self._candles: dict[str, Bars] = {}
        self._quotes: dict[str, QuoteBars] = {}
        self.symbols: dict[str, SymbolInfo] = {}

        found: dict[str, SymbolInfo] = {}
        for use in spec.uses:
            found |= self._symbols_of(use.source.id, use.source.name, use.symbols)
        charts = list(dict.fromkeys(c.symbol for c in spec.charts))
        trading_name = spec.trading.source.name
        if missing := [s.partition(":")[2] for s in charts if s.startswith(f"{self._trading}:") and s not in found]:
            raise SourceError(f"{trading_name} has no {', '.join(missing)} for this session's dates.")
        tradable = {id for id, s in found.items() if s.tradable and id.startswith(f"{self._trading}:")
                    and isinstance(sources[self._trading], TradePrices)}
        if not tradable:
            raise SourceError(f"{trading_name} has nothing to trade for this session's dates.")
        # The first symbol's bars tell the feed when the market is open, so let it be one that is used.
        used = [s for s in charts if s in tradable]
        rest = [s for s in found if s in tradable]
        self.symbols = {s: found[s] for s in dict.fromkeys([*used, *rest, *found])}
        self.tradable = frozenset(tradable)
        for id in self.symbols:                             # find out now what is wrong with a reference
            if not id.startswith(f"{self._trading}:"):
                self.bars(id)

    def _symbols_of(self, source_id: str, source_name: str, chosen: list[str] | None) -> dict[str, SymbolInfo]:
        source = self.sources.get(source_id)
        if source is None:                                  # keep its charts' places
            self.problems.append(f"{source_name} can't be opened, so its charts are empty.")
            return {symbol_id(source_id, s): SymbolInfo(s, "Not available") for s in chosen or ()}
        years = set(range(_year(self._start), _year(self._end - 1) + 1))
        have = {s.symbol: s for s in source.symbols()}
        if chosen is None:
            return {symbol_id(source_id, s): i for s, i in have.items() if i.years is None or years & set(i.years)}
        if gone := [s for s in chosen if s not in have]:
            self.problems.append(f"{source_name} no longer has {', '.join(gone)}.")
        return {symbol_id(source_id, s): have[s] for s in chosen if s in have}

    def _split(self, id: str) -> tuple[Source | None, str]:
        source_id, _, symbol = id.partition(":")
        return self.sources.get(source_id), symbol

    def add(self, new: Addition) -> None:
        source_id = new.source.id
        self.sources[source_id] = new.opened
        self._names[source_id] = new.source.name
        for info, bars in new.symbols:
            id = symbol_id(source_id, info.symbol)
            self.symbols[id] = info
            self._candles[id] = bars
            if new.tradable and info.tradable:
                self.tradable |= {id}

    # ---- for the charts

    def instruments(self) -> list[ChartInstrument]:
        return [chart_instrument(self._names[id.partition(":")[0]], id, s) for id, s in self.symbols.items()]

    def bars(self, id: str) -> Bars:
        if id not in self._candles:
            self._candles[id] = self._read(id)
        return self._candles[id]

    def _read(self, id: str) -> Bars:
        source, symbol = self._split(id)
        try:
            if source is None:
                return _NOTHING
            return read_candles(source, self.symbols[id], self._start, self._end, self._from)
        except SourceError as exc:
            if id in self.tradable:
                raise
            self.problems.append(str(exc))
            return _NOTHING

    # ---- for the trade engine

    def trading_instruments(self) -> list[Instrument]:
        return [s.instrument(id) for id, s in self.symbols.items() if id in self.tradable]

    def _load(self, id: str) -> QuoteBars:
        if id not in self._quotes:
            source, symbol = self._split(id)
            self._quotes[id] = source.quotes(symbol, self._start - _BEFORE, self._end - self.symbols[id].resolution + 1)
        return self._quotes[id]

    def _finished(self, id: str, clock: int) -> int:
        """How many bars are complete at `clock` (seconds)."""
        return int(np.searchsorted(self._load(id).time, clock - self.symbols[id].resolution, side="right"))

    def quote(self, id: str, clock: int) -> Quote | None:
        """The last price known at `clock`."""
        q, n = self._load(id), self._finished(id, clock)
        return Quote(float(q.bid.close[n - 1]), float(q.ask.close[n - 1])) if n else None

    def next_price(self, id: str, clock: int) -> int | None:
        """When the market is closed at `clock`: when its next price is known, 0 if never. None while it is open.

        The gaps in the prices tell, so breaks, weekends and holidays are right for every symbol and source.
        """
        time, resolution = self._load(id).time, self.symbols[id].resolution
        n = self._finished(id, clock)
        last = int(time[n - 1]) + resolution if n else 0
        if n == len(time):
            return 0 if clock - last >= _CLOSED else None
        return int(time[n]) + resolution if int(time[n]) - last >= _CLOSED else None

    def finished(self, id: str, after: int, clock: int, *, last_only: bool = False) -> list[PriceBar]:
        """The bars completed after `after` and up to `clock`, or just the newest of them."""
        q = self._load(id)
        i, j = self._finished(id, after), self._finished(id, clock)
        if last_only:
            i = max(i, j - 1)
        times = (q.time[i:j] * 1000).tolist()
        bids, asks = (zip(*(p[i:j].tolist() for p in side)) for side in (q.bid, q.ask))
        length = self.symbols[id].resolution * 1000
        return [PriceBar(id, t, t + length, Range(*b), Range(*a)) for t, b, a in zip(times, bids, asks)]

    def ticks(self, id: str, start: int, end: int) -> Sequence[Tick] | None:
        source, symbol = self._split(id)
        return source.ticks(symbol, start, end) if isinstance(source, TickData) else None


def _year(seconds: int) -> int:
    return int(np.datetime64(seconds, "s").astype("datetime64[Y]").astype(int)) + 1970
