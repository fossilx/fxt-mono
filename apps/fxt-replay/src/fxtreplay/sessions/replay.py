"""ReplaySession: an open session. Ties together its file, its prices, the replay clock and the trade engine.

    session = ReplaySession(folder.open("london-breakouts"), {"lake": source})
    session.feed.step("15")                             # charts, fills and the file all follow the feed
    with session.trading("lake:EURUSD") as engine:      # saved at the end of the block
        engine.open_trade("lake:EURUSD", Side.BUY, 10_000, stop=1.0820)
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime

from fxtcharts import ReplayFeed

from ..sources import Source, SourceError
from ..trading import Event, Tick, TradeEngine, TradingError, conversion_symbols, missing_rates
from .data import Addition, SessionData
from .file import SessionFile
from .spec import SessionSpec, SourceUse, symbol_id


class ReplaySession:
    def __init__(self, file: SessionFile, sources: Mapping[str, Source], spec: SessionSpec | None = None):
        """`sources` by id: the trading source, and the references that could be opened. `spec`: instead of the file's."""
        self.file = file
        self.spec = spec or file.spec
        self.data = SessionData(self.spec, sources)
        self.warning = " ".join(self.data.problems) or None     # for the user; the session goes on
        clock = file.clock // 1000
        self.feed = ReplayFeed(self.data, clock, first=self.spec.start)
        self.engine = TradeEngine(self.spec.account.spec(), self.data.trading_instruments(), ticks=self._ticks, closed=self.closed,
                                  events=file.events(), next_id=file.next_id)
        self._listeners: list[Callable[[], None]] = []
        self._stop = self.feed.listen(self._moved)      # before any chart, so fills are ready when they draw
        self._restore()

    def _restore(self) -> None:
        now = self.feed.cursor
        used = {t.symbol for t in self.engine.open_trades} | {o.symbol for o in self.engine.orders}
        # Later than `now` only if the data got shorter since the last time.
        undone = self.engine.rewind(now * 1000, self._quotes({s for u in used for s in self._needed(u)}, now))
        self._revision = self.engine.revision
        if undone:
            self.file.save(self.engine.now, self.engine.events, self.engine.next_id, undone, self.file.clock)

    def _ticks(self, symbol: str, start: int, end: int) -> Sequence[Tick] | None:
        try:
            return self.data.ticks(symbol, start, end)
        except SourceError as exc:                      # the bars will do; don't stop halfway a move
            self.warning = f"{exc} Fills use the bars instead."
            return None

    def closed(self, symbol: str) -> str:
        """Why nothing can be traded at the market now, "" while it is open."""
        at = self.data.next_price(symbol, self.feed.cursor)
        if at is None:
            return ""
        name = symbol.rpartition(":")[2]
        if not at:
            return f"{name} has no more prices in this session."
        return f"The market for {name} is closed. Its next price comes on {datetime.fromtimestamp(at, UTC):%a %d %b, %H:%M} UTC."

    def close(self) -> None:
        self._stop()
        self.file.close()

    def listen(self, listener: Callable[[], None]) -> None:
        """Call `listener` when trades or their prices may have changed."""
        self._listeners.append(listener)

    def add(self, new: Addition) -> None:
        """More symbols, which the session keeps. The feed has them right away, up to its own time."""
        self.data.add(new)
        names, spec = [info.symbol for info, _ in new.symbols], self.spec
        if new.source.id == spec.trading.source.id:
            use = spec.trading
            if use.symbols is not None:
                use = use.model_copy(update={"symbols": list(dict.fromkeys([*use.symbols, *names]))})
            spec = spec.model_copy(update={"trading": use})
        else:
            uses = {use.source.id: use for use in spec.references}
            old = uses.get(new.source.id) or SourceUse(source=new.source, symbols=[])
            uses[new.source.id] = old.model_copy(update={"symbols": list(dict.fromkeys([*(old.symbols or ()), *names]))})
            spec = spec.model_copy(update={"references": [*uses.values()]})
        self.spec = spec
        self.file.save_spec(spec)
        for info, _ in new.symbols:
            if (id := symbol_id(new.source.id, info.symbol)) in self.data.tradable:
                self.engine.add(info.instrument(id))
        self.feed.refresh()

    # ------------------------------------------------------------------ trading

    @contextmanager
    def trading(self, *symbols: str) -> Iterator[TradeEngine]:
        """The engine, with current prices for `symbols`; what was done is saved afterwards."""
        for symbol in symbols:
            self.watch(symbol)
        try:
            yield self.engine
        finally:
            self._save()
        self._notify()

    def watch(self, symbol: str) -> None:
        """Keep the engine's price of `symbol` current, and of the pairs that convert its money."""
        if symbol not in self.data.tradable:
            raise TradingError(f"{symbol.rpartition(':')[2]} is for reference only.")
        missing = self._needed(symbol) - self.engine.quotes.keys()
        self.engine.quotes.update(self._quotes(missing, self.feed.cursor))

    def _needed(self, symbol: str) -> set[str]:
        home = self.spec.account.currency
        every = self.engine.instruments.values()
        return {symbol}.union(*(conversion_symbols(every, c, home) or () for c in self.engine.instruments[symbol].currencies))

    def _quotes(self, symbols: set[str], clock: int) -> dict:
        return {s: q for s in symbols if (q := self.data.quote(s, clock))}

    def missing_rates(self) -> list[str]:
        """Currencies that can't be converted: trading them needs a fixed rate."""
        account = self.spec.account
        return [c for c in missing_rates(self.engine.instruments.values(), account.currency)
                if c not in account.fixed_rates]

    @property
    def exposed(self) -> bool:
        """Whether a trade or order is open, so every bar has to be looked at."""
        return bool(self.engine.open_trades or self.engine.orders)

    # ------------------------------------------------------------------ the clock

    def undone_by(self, clock: int) -> list[Event]:
        """What moving the feed back to `clock` (seconds) would undo; ask the user first if there is any."""
        return self.engine.undone_by(clock * 1000)

    def _moved(self, before: int, _reload: bool) -> None:
        now, undone = self.feed.cursor, []
        if now < before:
            undone = self.engine.rewind(now * 1000, self._quotes(set(self.engine.quotes), now))
        else:
            # Every bar where it may matter, and only the last price elsewhere.
            used = {t.symbol for t in self.engine.open_trades} | {o.symbol for o in self.engine.orders}
            exact = {s for u in used for s in self._needed(u)}
            bars = []
            for symbol in exact | self.engine.quotes.keys():
                bars += self.data.finished(symbol, before, now, last_only=symbol not in exact)
            self.engine.advance(now * 1000, bars)
        self._save(undone, before * 1000)
        self._notify()

    # ------------------------------------------------------------------

    def _save(self, undone: list[Event] | None = None, left_at: int = 0) -> None:
        e = self.engine
        if e.revision == self._revision:
            self.file.save_clock(e.now)
            return
        self.file.save(e.now, e.events, e.next_id, undone or (), left_at)
        self._revision = e.revision

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()
