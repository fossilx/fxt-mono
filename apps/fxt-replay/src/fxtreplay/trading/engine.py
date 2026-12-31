"""TradeEngine: takes commands and prices, gives events. No Qt, no files, no charts.

    engine = TradeEngine(AccountSpec(), [Instrument("EURUSD", "EUR", "USD")])
    engine.advance(now, bars)                                   # finished bars, from the replay
    engine.open_trade("EURUSD", Side.BUY, 10_000, stop=1.0820)  # at the last bar's close
    engine.advance(later, more_bars)                            # may fill orders, stops and targets

A strategy can drive it the same way a user does.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, replace
from itertools import groupby
from types import EllipsisType
from typing import Any

from . import fills
from .account import AccountSpec, ClosedStats, OpenStats, Rates, closed_stats, profit, units_for_risk
from .fills import Entered
from .model import (
    Close, EntryType, Event, Instrument, Kind, Order, PriceBar, Quote, Reason, Side, Tick, TickLoader, Trade,
    TradingError,
)
from .state import State, order_values, trade_values

type Price = float | None
KEEP = ...                                          # "leave this as it is", since None means "remove it"


class TradeEngine:
    def __init__(self, account: AccountSpec, instruments: Iterable[Instrument], *,
                 ticks: TickLoader | None = None, closed: Callable[[str], str] | None = None,
                 events: Iterable[Event] = (), next_id: int = 1):
        """`closed` says why a symbol can't be traded at the market now, or "" if it can.
        `events` and `next_id` restore a saved session; call `rewind(now, quotes)` after to set its prices."""
        self.account = account
        self.instruments = {i.symbol: i for i in instruments}
        self.quotes: dict[str, Quote] = {}
        self.now = 0
        self.events: list[Event] = list(events)
        self.next_id = next_id                      # never goes back, so ids stay unique after a rewind
        self._ticks = ticks
        self._closed = closed
        self.revision = 0                           # changes whenever the events do
        self._time = 0                              # when the bar being run becomes known
        self._rates = Rates(account, self.instruments, self.quotes)
        self._state = State(account.balance, self.events)

    def add(self, instrument: Instrument) -> None:
        """Another one that can be traded from now on."""
        self.instruments[instrument.symbol] = instrument
        self._rates.add(instrument)

    # ------------------------------------------------------------------ reading

    @property
    def balance(self) -> float:
        return self._state.balance

    @property
    def orders(self) -> list[Order]:
        """Pending ones."""
        return list(self._state.orders.values())

    @property
    def open_trades(self) -> list[Trade]:
        return self._state.open_trades()

    @property
    def closed_trades(self) -> list[Trade]:
        """In the order they were closed."""
        return [self._state.trades[i] for i in self._state.closed]

    def trade(self, trade_id: int) -> Trade:
        if trade_id not in self._state.trades:
            raise TradingError(f"There is no trade {trade_id}.")
        return self._state.trades[trade_id]

    def order(self, order_id: int) -> Order:
        if order_id not in self._state.orders:
            raise TradingError(f"There is no pending order {order_id}.")
        return self._state.orders[order_id]

    def history(self, *, trade: int | None = None, order: int | None = None) -> list[Event]:
        """The events of a trade (with the order it came from) or of an order."""
        if trade is not None:
            order = self.trade(trade).order
        return [e for e in self.events
                if (trade is not None and e.trade == trade) or (order is not None and e.order == order)]

    def quote(self, symbol: str) -> Quote:
        self._instrument(symbol)
        if symbol not in self.quotes:
            raise TradingError(f"There is no price for {self.instruments[symbol].name} yet.")
        return self.quotes[symbol]

    def profit_of(self, trade: Trade) -> float:
        """Of the open part, at the current price and before the commission for closing."""
        return self._profit(trade, self.quote(trade.symbol).to_close(trade.side), trade.open_units)

    def rate(self, currency: str) -> float:
        """What one unit of `currency` is worth in the account's."""
        return self._rates.to_account(currency)

    def open_stats(self) -> OpenStats:
        trades = self.open_trades
        margin = risk = 0.0
        for t in trades:
            i = self.instruments[t.symbol]
            value = i.market.value(i, t.open_units, self.quote(t.symbol).mid, self._rates.to_account)
            margin += value / (i.leverage or self.account.leverage)
            if t.stop is not None:
                now = self.quote(t.symbol).to_close(t.side)
                risk += max(0.0, (now - t.stop) * t.side.sign * t.open_units * self._rates.to_account(i.quote))
        return OpenStats(
            trades=len(trades), balance=self.balance, profit=sum(map(self.profit_of, trades)),
            realized=sum(t.realized for t in trades), used_margin=margin, risk=risk,
            without_stop=sum(t.stop is None for t in trades),
        )

    def closed_stats(self) -> ClosedStats:
        return closed_stats(self.closed_trades)

    def size_for_risk(self, symbol: str, side: Side, percent: float, stop: float, price: float | None = None) -> int:
        """Units that lose `percent` of the balance if the stop is hit; `price` for a pending order."""
        entry = self.quote(symbol).to_open(side) if price is None else price
        return units_for_risk(self.balance * percent / 100, entry, stop,
                              self._rates.to_account(self.instruments[symbol].quote))

    # ------------------------------------------------------------------ commands

    def open_trade(self, symbol: str, side: Side, units: int, *, stop: Price = None, target: Price = None,
                   trail: Price = None, tags: Sequence[str] = (), note: str = "") -> Trade:
        """A market order: fills now, at the current ask for a buy or bid for a sell."""
        quote = self.quote(symbol)
        self._check_market(symbol)
        self._check_units(units)
        if any(t.side is not side for t in self._state.open_trades(symbol)):
            raise TradingError(f"There is an open trade in the other direction on {self.instruments[symbol].name}. Close it first.")
        stop, target, trail = self._rounded(symbol, stop, target, trail)
        self._check_exits(side, quote.to_close(side), stop, target, trail, "the current price")
        trade = self._new_trade(symbol, side, units, quote.to_open(side), self.now, stop, target, trail,
                                quote.to_close(side), tags=tuple(tags))
        self._record(Kind.TRADE_OPENED, trade=trade.id, new=trade_values(trade), note=note)
        return trade

    def place_order(self, symbol: str, side: Side, type: EntryType, units: int, price: float, *,
                    stop: Price = None, target: Price = None, trail: Price = None, tags: Sequence[str] = (),
                    note: str = "") -> Order:
        """A pending entry. It is allowed while an opposite trade is open, but cancelled if it fills then."""
        self._check_units(units)
        self._rates.to_account(self._instrument(symbol).quote)              # refuse now, not when it fills
        price, stop, target, trail = self._rounded(symbol, price, stop, target, trail)
        order = Order(self._take_id(), symbol, side, type, units, price, stop, target, trail, tuple(tags))
        self._check_order(order)
        self._record(Kind.ORDER_PLACED, order=order.id, new=order_values(order), note=note)
        return order

    def change_order(self, order_id: int, *, units: int | EllipsisType = KEEP, price: float | EllipsisType = KEEP,
                     stop: Price | EllipsisType = KEEP, target: Price | EllipsisType = KEEP,
                     trail: Price | EllipsisType = KEEP, note: str = "") -> Order:
        order = self.order(order_id)
        new = self._differences(order, units=units, price=price, stop=stop, target=target, trail=trail)
        if new:
            changed = replace(order, **new)
            self._check_units(changed.units)
            self._check_order(changed)
            self._record(Kind.ORDER_CHANGED, order=order_id, new=new, old={k: getattr(order, k) for k in new},
                         note=note)
        return self.order(order_id)

    def cancel_order(self, order_id: int, note: str = "") -> None:
        self.order(order_id)
        self._record(Kind.ORDER_CANCELLED, order=order_id, new={"reason": "user"}, note=note)

    def change_trade(self, trade_id: int, *, stop: Price | EllipsisType = KEEP, target: Price | EllipsisType = KEEP,
                     trail: Price | EllipsisType = KEEP, note: str = "") -> Trade:
        trade = self._open_trade(trade_id)
        new = self._differences(trade, stop=stop, target=target, trail=trail)
        if new:
            changed = replace(trade, **new)
            price = self.quote(trade.symbol).to_close(trade.side)
            self._check_exits(trade.side, price, changed.stop if "stop" in new else None,
                              changed.target if "target" in new else None, changed.trail, "the current price")
            if new.get("trail") is not None:
                followed = self._follow(changed, price)
                if followed != trade.stop:
                    new["stop"] = followed
            elif changed.trail is not None and changed.stop is None:
                raise TradingError("A trailing stop needs its stop. Turn trailing off to remove it.")
            self._record(Kind.TRADE_CHANGED, trade=trade_id, new=new, old={k: getattr(trade, k) for k in new},
                         note=note)
        return self.trade(trade_id)

    def close_trade(self, trade_id: int, units: int | None = None, note: str = "") -> Trade:
        """Close all of it, or `units` of it, at the current price."""
        trade = self._open_trade(trade_id)
        units = trade.open_units if units is None else units
        self._check_units(units)
        if units > trade.open_units:
            raise TradingError(f"Only {trade.open_units:,} units are still open.")
        self._check_market(trade.symbol)
        self._close(trade, units, self.quote(trade.symbol).to_close(trade.side), Reason.USER, self.now, note=note)
        return self.trade(trade_id)

    def set_tags(self, tags: Sequence[str], *, trade: int | None = None, order: int | None = None) -> None:
        if (trade is None) == (order is None):
            raise TypeError("give a trade or an order")
        item = self.order(order) if trade is None else self.trade(trade)
        self._record(Kind.TAGS, trade=trade, order=order, new={"tags": list(tags)}, old={"tags": list(item.tags)})

    def add_note(self, trade_id: int, note: str) -> Event:
        """A note that doesn't belong to a change. Works on closed trades too."""
        self.trade(trade_id)
        return self._record(Kind.NOTE, trade=trade_id, note=note)

    def set_note(self, seq: int, note: str) -> Event:
        """Write or replace the note of something that already happened, e.g. a dragged stop."""
        for n, event in enumerate(self.events):
            if event.seq == seq:
                self.events[n] = replace(event, note=note)
                self.revision += 1
                return self.events[n]
        raise TradingError("That change is no longer part of the session.")

    # ------------------------------------------------------------------ the clock

    def advance(self, now: int, bars: Iterable[PriceBar]) -> list[Event]:
        """Move the clock to `now`. `bars` are the bars finished since the last call, for every symbol
        that is traded or needed to convert money."""
        if now < self.now:
            raise ValueError("use rewind() to go back")
        first = len(self.events)
        ordered = sorted(bars, key=lambda b: (b.end, b.symbol))
        for bar in ordered:
            if bar.end > now or bar.end <= self.now and bar.symbol in self.quotes:
                raise ValueError(f"bar of {bar.symbol} ending at {bar.end} is outside {self.now}..{now}")
        for _, together in groupby(ordered, key=lambda b: b.end):
            together = list(together)
            for bar in together:
                self._run(bar)
            for bar in together:                                # after all of them, so their order can't matter
                self.quotes[bar.symbol] = Quote(bar.bid.close, bar.ask.close)
        self.now = now
        return self.events[first:]

    def undone_by(self, time: int) -> list[Event]:
        """What rewind(time) would undo. Trailing moves are left out: they need no warning."""
        return [e for e in self.events if e.time > time and e.kind is not Kind.TRADE_TRAILED]

    def rewind(self, time: int, quotes: Mapping[str, Quote]) -> list[Event]:
        """Go back to `time`, with the prices of that moment. Returns every event that was undone."""
        undone = [e for e in self.events if e.time > time]
        self.events = [e for e in self.events if e.time <= time]
        self._state = State(self.account.balance, self.events)
        self.quotes.clear()
        self.quotes.update(quotes)
        self.now = time
        self.revision += 1
        return undone

    # ------------------------------------------------------------------ one bar

    def _run(self, bar: PriceBar) -> None:
        trades, orders = self._state.open_trades(bar.symbol), self._state.orders_on(bar.symbol)
        if trades or orders:
            ticks = self._ticks(bar.symbol, bar.start, bar.end) if self._ticks and self._unclear(bar) else None
            self._time = bar.end
            if ticks:
                self._run_ticks(bar, ticks)
            else:
                self._run_prices(bar)

    def _unclear(self, bar: PriceBar) -> bool:
        """Whether the order of the bar's prices matters, so ticks are worth loading."""
        sides = {t.side for t in self._state.open_trades(bar.symbol)}
        for t in self._state.open_trades(bar.symbol):
            if all(fills.touched(t.stop, t.target, t.side, bar)) or fills.trail_reaches(t.trail, t.stop, t.side, bar):
                return True
        for o in self._state.orders_on(bar.symbol):
            if fills.entry_fill(o, bar):
                sides.add(o.side)
                if any(fills.touched(o.stop, o.target, o.side, bar)) or o.trail is not None:
                    return True
        return len(sides) > 1

    def _run_prices(self, bar: PriceBar) -> None:
        exited: set[Side] = set()
        for trade in self._state.open_trades(bar.symbol):
            if self._run_exit(trade, bar, Entered.BEFORE):
                exited.add(trade.side)

        reached = [(o, *f) for o in self._state.orders_on(bar.symbol) if (f := fills.entry_fill(o, bar))]
        # The nearest to the open first; those the market gapped past fill at the open itself.
        def distance(item: tuple[Order, float, Entered]) -> float:
            order, price, entered = item
            return 0 if entered is Entered.BEFORE else abs(price - (bar.ask if order.side is Side.BUY else bar.bid).open)

        sides = {o.side for o, _, _ in reached}
        for order, price, entered in sorted(reached, key=distance):
            # Another direction was involved in the same bar, so what came first is a guess.
            guess = len(sides | exited) > 1 or any(t.side is not order.side
                                                   for t in self._state.open_trades(bar.symbol))
            trade = self._fill_order(order, price, bar.ask.open - bar.bid.open, bar.start, guess)
            if trade and self._run_exit(trade, bar, entered):
                exited.add(trade.side)

    def _run_exit(self, trade: Trade, bar: PriceBar, entered: Entered) -> bool:
        """Close the trade or move its trailing stop, as far as this bar tells. True when it closed."""
        out, missed = fills.exit_fill(trade, bar, entered)
        if out:
            self._close(trade, trade.open_units, out.price, out.reason, bar.start, out.ambiguous)
            return True
        flag = {"ambiguous": True} if missed else {}
        if trade.trail is not None:
            # The bar was checked against the old stop; only now may it move the stop. After a limit entry
            # its best price may be from before the trade: use the close.
            sign, p = trade.side.sign, fills.exit_prices(bar, trade.side)
            highest = self._follow(trade, p.high * sign)
            stop = highest if entered is not Entered.LIMIT else self._follow(trade, p.close * sign)
            if stop != highest:
                flag = {"ambiguous": True}
            if stop != trade.stop:
                if stop * sign >= p.close:                      # it was hit on the way to the close
                    self._close(trade, trade.open_units, p.close * sign, Reason.STOP, bar.start, True)
                    return True
                if p.low <= stop * sign:
                    flag = {"ambiguous": True}                  # it may have been
                self._trail(trade, stop, flag)
                return False
        if flag and not trade.ambiguous:
            self._trail(trade, trade.stop, flag)
        return False

    def _run_ticks(self, bar: PriceBar, ticks: Sequence[Tick]) -> None:
        """The same rules, one tick at a time. Only the first tick can be a gap."""
        trailed: dict[int, float] = {}                          # reported once, not for every tick

        def settle(trade: Trade) -> Trade:
            stop = trailed.pop(trade.id, None)
            recorded = self._state.trades[trade.id]
            if stop is not None and stop != recorded.stop:
                self._trail(recorded, stop, {})
            return self._state.trades[trade.id]

        def meet(trade: Trade, tick: Tick, gap: bool) -> None:
            price = Quote(tick.bid, tick.ask).to_close(trade.side)
            trade = replace(trade, stop=trailed.get(trade.id, trade.stop))
            if out := fills.past(trade, price):
                level = trade.stop if out.reason is Reason.STOP else trade.target
                self._close(settle(trade), trade.open_units, price if gap else level, out.reason, tick.time)
            elif trade.trail is not None:
                trailed[trade.id] = self._follow(trade, price)

        for n, tick in enumerate(ticks):
            quote = Quote(tick.bid, tick.ask)
            for trade in self._state.open_trades(bar.symbol):
                meet(trade, tick, gap=n == 0)
            for order in self._state.orders_on(bar.symbol):
                sign, price = order.side.sign, quote.to_open(order.side)
                beyond = (price - order.price) * sign * (-1 if order.type is EntryType.LIMIT else 1)
                if beyond >= 0:
                    spread = tick.ask - tick.bid
                    trade = self._fill_order(order, order.price if n else price, spread, tick.time)
                    if trade is None:
                        continue
                    if out := fills.past(trade, trade.price - spread * sign):
                        self._close(trade, trade.open_units, out.price, out.reason, tick.time)
                    else:
                        meet(trade, tick, gap=False)            # the price went on from the order's to the tick's
        for trade in self._state.open_trades(bar.symbol):
            settle(trade)

    # ------------------------------------------------------------------ recording

    def _record(self, kind: Kind, *, trade: int | None = None, order: int | None = None,
                new: dict[str, Any] | None = None, old: dict[str, Any] | None = None, note: str = "",
                time: int | None = None) -> Event:
        event = Event(self._take_id(), self.now if time is None else time, kind, order, trade, new or {}, old or {},
                      note)
        self._state.apply(event)
        self.events.append(event)
        self.revision += 1
        return event

    def _new_trade(self, symbol: str, side: Side, units: int, price: float, at: int, stop: Price, target: Price,
                   trail: Price, closing_price: float, **more: Any) -> Trade:
        for currency in reversed(self.instruments[symbol].currencies):      # refuse what can't be valued
            self._rates.to_account(currency)
        trade = Trade(self._take_id(), symbol, side, units, price, at, stop, target, trail,
                      self.account.commission(self.instruments[symbol], units), **more)
        return replace(trade, stop=self._follow(trade, closing_price)) if trail is not None else trade

    def _fill_order(self, order: Order, price: float, spread: float, at: int, ambiguous: bool = False) -> Trade | None:
        if any(t.side is not order.side for t in self._state.open_trades(order.symbol)):
            self._record(Kind.ORDER_CANCELLED, order=order.id, new={"reason": "opposite trade"}, time=self._time)
            return None
        trade = self._new_trade(order.symbol, order.side, order.units, price, at, order.stop, order.target,
                                order.trail, price - spread * order.side.sign, order=order.id, tags=order.tags, ambiguous=ambiguous)
        self._record(Kind.TRADE_OPENED, trade=trade.id, order=order.id, new=trade_values(trade), time=self._time)
        return trade

    def _close(self, trade: Trade, units: int, price: float, reason: Reason, at: int, ambiguous: bool = False,
               note: str = "") -> None:
        close = Close(at, units, price, reason, self._profit(trade, price, units),
                      self.account.commission(self.instruments[trade.symbol], units))
        self._record(Kind.TRADE_CLOSED, trade=trade.id, new={**asdict(close), "ambiguous": ambiguous}, note=note,
                     time=self.now if reason is Reason.USER else self._time)

    def _trail(self, trade: Trade, stop: Price, flag: dict[str, bool]) -> None:
        self._record(Kind.TRADE_TRAILED, trade=trade.id, new={"stop": stop, **flag}, old={"stop": trade.stop},
                     time=self._time)

    # ------------------------------------------------------------------ helpers

    def _take_id(self) -> int:
        self.next_id += 1
        return self.next_id - 1

    def _instrument(self, symbol: str) -> Instrument:
        if symbol not in self.instruments:
            raise TradingError(f"This session has no symbol {symbol}.")
        return self.instruments[symbol]

    def _check_market(self, symbol: str) -> None:
        if self._closed and (why := self._closed(symbol)):
            raise TradingError(why)

    def _open_trade(self, trade_id: int) -> Trade:
        trade = self.trade(trade_id)
        if not trade.is_open:
            raise TradingError(f"Trade {trade_id} is already closed.")
        return trade

    def _profit(self, trade: Trade, price: float, units: int) -> float:
        return profit(trade.side, trade.price, price, units,
                      self._rates.to_account(self.instruments[trade.symbol].quote))

    def _follow(self, trade: Trade, price: float) -> float:
        """Where the trailing stop belongs once the market has reached `price`. It never moves back."""
        sign = trade.side.sign
        stop = round(price - trade.trail * sign, self.instruments[trade.symbol].digits)
        return stop if trade.stop is None else sign * max(stop * sign, trade.stop * sign)

    def _rounded(self, symbol: str, *prices: Price) -> tuple[Any, ...]:
        digits = self._instrument(symbol).digits
        return tuple(None if p is None else round(p, digits) for p in prices)

    def _differences(self, item: Order | Trade, **values: Any) -> dict[str, Any]:
        digits = self.instruments[item.symbol].digits
        given = {k: round(v, digits) if v is not None and k != "units" else v
                 for k, v in values.items() if v is not KEEP}
        return {k: v for k, v in given.items() if v != getattr(item, k)}

    @staticmethod
    def _check_units(units: int) -> None:
        if not isinstance(units, int) or units <= 0:
            raise TradingError("The size must be a whole number of units above zero.")

    @staticmethod
    def _check_exits(side: Side, price: float, stop: Price, target: Price, trail: Price, what: str) -> None:
        below, above = ("below", "above") if side is Side.BUY else ("above", "below")
        if stop is not None and stop * side.sign >= price * side.sign:
            raise TradingError(f"The stop must be {below} {what}.")
        if target is not None and target * side.sign <= price * side.sign:
            raise TradingError(f"The target must be {above} {what}.")
        if trail is not None and trail <= 0:
            raise TradingError("The trailing distance must be above zero.")

    def _check_order(self, order: Order) -> None:
        now = self.quote(order.symbol).to_open(order.side)
        ahead = (order.price - now) * order.side.sign           # above the market for a buy
        if (ahead >= 0) if order.type is EntryType.LIMIT else (ahead <= 0):
            other = "below" if (order.type is EntryType.LIMIT) == (order.side is Side.BUY) else "above"
            raise TradingError(f"A {order.side} {order.type} order must be {other} the current price.")
        self._check_exits(order.side, order.price, order.stop, order.target, order.trail, "the order's price")
