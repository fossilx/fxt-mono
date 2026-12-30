"""The "New trade" panel: an order being prepared, at the market or at a price, with its lines on the charts."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from fxtcharts import ChartModel, Line

from ..sessions import ReplaySession
from ..sources import SourceError
from ..trading import LOT, EntryType, Side, TradingError
from .text import money, pips, pips_text, price_text, read_number, size_text

GROUP = "ticket"
SIZES = {"lots": 0.1, "units": 10_000.0, "risk": 1.0}


class Ticket(QObject):
    changed = Signal()
    failed = Signal(str)

    def __init__(self, session: ReplaySession, charts: ChartModel, parent: QObject):
        super().__init__(parent)
        self._session = session
        self._charts = charts
        self._side = Side.BUY
        self._mode = "lots"
        self._sizes = dict(SIZES)                        # each way of sizing remembers its own number
        self._clear()
        charts.activeChanged.connect(self._symbol_changed)
        self._symbol = ""
        self._symbol_changed()

    # ------------------------------------------------------------------ what it holds

    def _clear(self) -> None:
        self._price: float | None = None                 # of a pending order; None is a market order
        self._exits: dict[str, float | None] = {"stop": None, "target": None}
        self._trail: float | None = None                 # a distance in price
        self._note = ""

    def _symbol_changed(self) -> None:
        if self._charts.activeSymbol == self._symbol:    # only the timeframe is another
            return
        self._symbol = self._charts.activeSymbol
        note = self._note
        self._clear()                                    # prices of another symbol mean nothing here
        self._note = note
        if self._symbol in self._session.data.tradable:
            try:
                self._session.watch(self._symbol)
            except (TradingError, SourceError) as exc:
                self.failed.emit(str(exc))
        self.refresh()

    def refresh(self) -> None:
        """Prices or settings changed."""
        self._show(self._price, self._exits)
        self.changed.emit()

    def _market(self) -> float | None:
        quote = self._session.engine.quotes.get(self._symbol)
        return quote.to_open(self._side) if quote else None

    def _entry(self) -> float | None:
        market = self._market()
        return market if self._price is None or market is None else self._price

    def _type(self, price: float) -> EntryType:
        """Which side of the market an order is on makes it a limit or a stop order, so nobody has to choose."""
        return EntryType.LIMIT if (price - self._market()) * self._side.sign < 0 else EntryType.STOP

    def _first_stop(self) -> float | None:
        """Where the stop is once the trade opens: a short trailing distance moves it at once."""
        stop = self._exits["stop"]
        if stop is None or self._trail is None:
            return stop
        quote, sign = self._session.engine.quotes[self._symbol], self._side.sign
        closes_at = self._entry() - (quote.ask - quote.bid) * sign
        return sign * max(stop * sign, (closes_at - self._trail * sign) * sign)

    def _digits(self) -> int:
        return self._session.data.symbols[self._symbol].digits

    def _with_entry(self, price: float) -> dict[str, float | None]:
        """The stop and target after moving the entry: they stay as far away as they were."""
        by = price - self._entry()
        return {k: None if p is None else round(p + by, self._digits()) for k, p in self._exits.items()}

    def _units(self, stop: float | None) -> int:
        size = self._sizes[self._mode]
        if self._mode == "risk":
            if stop is None:
                raise TradingError("A size in % risk needs a stop.")
            return self._session.engine.size_for_risk(self._symbol, self._side, size, stop, price=self._price)
        return round(size * LOT) if self._mode == "lots" else round(size)

    def _outcome(self, price: float, units: int) -> float:
        """Profit or loss in account money if this trade closed at `price`."""
        rate = self._session.engine.rate(self._session.data.symbols[self._symbol].quote)
        return (price - self._entry()) * self._side.sign * units * rate

    # ------------------------------------------------------------------ lines

    def _show(self, price: float | None, exits: dict[str, float | None]) -> None:
        market, lines = self._market(), []
        if market is not None:
            entry = market if price is None else price
            if price is not None:
                lines.append(Line("entry", price, f"New {self._side} {self._type(price)}", "@accent", "dotted",
                                  draggable=True))
            for name, color in (("stop", "@negative"), ("target", "@positive")):
                if (at := exits[name]) is not None:
                    distance = pips(self._session, self._symbol, (at - entry) * self._side.sign)
                    label = "trailing stop" if name == "stop" and self._trail is not None else name
                    lines.append(Line(name, at, f"New {label}  {distance}", color, "dotted", draggable=True))
        if lines:
            self._charts.set_lines(GROUP, self._symbol, lines)
        else:
            self._charts.clear_lines(GROUP)

    def dragged(self, line: str, price: float) -> None:
        if line == "entry":
            self._show(price, self._with_entry(price))
        else:
            self._show(self._price, {**self._exits, line: price})

    def moved(self, line: str, price: float) -> None:
        if line == "entry":
            self._exits, self._price = self._with_entry(price), price
        else:
            self._exits[line] = price
        self.refresh()

    # ------------------------------------------------------------------ for QML

    @Property("QVariantMap", notify=changed)
    def view(self) -> dict[str, Any]:
        s = self._session
        info = s.data.symbols.get(self._symbol)
        out = {
            "symbol": info.symbol if info else "", "tradable": self._symbol in s.data.tradable,
            "side": self._side.value, "mode": self._mode, "size": self._sizes[self._mode],
            "pending": self._price is not None, "type": "", "price": "", "stop": "", "target": "", "trail": "", "bid": "", "ask": "", "entry": "", "sizeText": "", "risk": "", "reward": "",
            "ratio": "", "problem": "", "currency": s.spec.account.currency, "note": self._note}
        quote, entry = s.engine.quotes.get(self._symbol), self._entry()
        if info is None or quote is None or entry is None:
            return out | {"problem": "There is no price for this symbol yet."}
        stop, target = self._first_stop(), self._exits["target"]
        out |= {"bid": price_text(info, quote.bid), "ask": price_text(info, quote.ask), "entry": price_text(info, entry),
                "stop": price_text(info, self._exits["stop"]), "target": price_text(info, target),
                "trail": pips_text(s, self._symbol, self._trail)}
        if self._price is not None:
            out |= {"type": self._type(entry).value, "price": price_text(info, entry)}
        try:
            units = self._units(stop)
            out["sizeText"] = size_text(units)
            loss = -self._outcome(stop, units) if stop is not None else None
            gain = self._outcome(target, units) if target is not None else None
            if loss is not None:
                share = 100 * loss / s.engine.balance if s.engine.balance > 0 else 0
                out["risk"] = f"{money(loss)} ({share:.2f}%)"
            if gain is not None:
                out["reward"] = money(gain)
            if loss and gain and loss > 0:
                out["ratio"] = f"1 : {gain / loss:.2f}"
            if units <= 0:
                out["problem"] = "The size is too small."
        except TradingError as exc:
            out["problem"] = str(exc)
        return out

    @Slot(str)
    def setSide(self, side: str) -> None:
        if side == self._side.value:
            return
        before, self._side = self._entry(), Side(side)
        if before is not None:                           # the stop and target change places, as far away as they were
            digits, entry = self._digits(), self._entry()
            for name, price in self._exits.items():
                if price is not None:
                    self._exits[name] = round(entry - (price - before), digits)
        self.refresh()

    @Slot(str)
    def setMode(self, mode: str) -> None:
        self._mode = mode
        self.refresh()

    @Slot(str)
    def setSize(self, text: str) -> None:
        value = read_number(text)
        if value is not None and value > 0:
            self._sizes[self._mode] = value
        self.refresh()

    @Slot(bool)
    def setPending(self, pending: bool) -> None:
        """Enter at a price instead of at the market. The line starts where a limit order would be."""
        if self._market() is None or pending == (self._price is not None):
            return
        if pending:
            self.moved("entry", round(self._market() - self._room() * self._side.sign, self._digits()))
        else:
            self._exits, self._price = self._with_entry(self._market()), None
            self.refresh()

    @Slot(str)
    def setPrice(self, text: str) -> None:
        if (value := read_number(text)) is not None and value > 0:
            self.moved("entry", round(value, self._digits()))
        else:
            self.refresh()

    @Slot(str, str)
    def setExit(self, name: str, text: str) -> None:
        """Type a price, or a distance in pips for "trail"; an empty text removes it."""
        value = read_number(text)
        if not text.strip():
            if name != "trail":
                self._exits[name] = None
            if name != "target":                         # a trailing stop needs its stop
                self._trail = None
        elif value is not None and value > 0:
            if name == "trail":
                self._set_trail(value * self._session.engine.instruments[self._symbol].pip)
            else:
                self._exits[name] = round(value, self._digits())
        self.refresh()

    def _set_trail(self, distance: float) -> None:
        self._trail = round(distance, self._digits())
        if self._exits["stop"] is None:
            self._exits["stop"] = round(self._entry() - self._trail * self._side.sign, self._digits())

    @Slot(str)
    def addExit(self, name: str) -> None:
        """Put it at a distance that suits the selected chart, ready to drag."""
        entry = self._entry()
        if entry is None:
            return
        room, stop = self._room(), self._exits["stop"]
        if name == "trail":                              # as far behind as the stop is now
            self._set_trail(abs(entry - stop) if stop is not None and stop != entry else room)
        else:
            away = -room if name == "stop" else 2 * room
            self._exits[name] = round(entry + away * self._side.sign, self._digits())
        self.refresh()

    def _room(self) -> float:
        """One and a half times the usual height of the chart's recent candles, but at least a few spreads."""
        bars = self._session.feed.bars(self._symbol, self._charts.activeTimeframe, limit=14)
        quote = self._session.engine.quotes[self._symbol]
        usual = float((bars.high - bars.low).mean()) if len(bars) else 0.0
        pip = self._session.engine.instruments[self._symbol].pip
        return max(1.5 * usual, 4 * (quote.ask - quote.bid), 5 * pip)

    @Slot(str)
    def setNote(self, note: str) -> None:
        self._note = note

    @Slot()
    def place(self) -> None:
        try:
            units = self._units(self._first_stop())
            more = {**self._exits, "trail": self._trail, "note": self._note.strip()}
            with self._session.trading(self._symbol) as engine:
                if self._price is None:
                    engine.open_trade(self._symbol, self._side, units, **more)
                else:
                    engine.place_order(self._symbol, self._side, self._type(self._price), units, self._price, **more)
        except TradingError as exc:
            self.failed.emit(str(exc))
            return
        self._clear()
        self.refresh()
