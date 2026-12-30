"""The "New trade" panel: a market order being prepared, with its stop and target as lines on the charts."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from fxtcharts import ChartModel, Line

from ..sessions import ReplaySession
from ..trading import LOT, Side, TradingError
from .text import money, pips, price_text, read_number, size_text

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
        self._exits: dict[str, float | None] = {"stop": None, "target": None}
        self._note = ""
        charts.activeChanged.connect(self._symbol_changed)
        self._symbol = ""
        self._symbol_changed()

    # ------------------------------------------------------------------ what it holds

    def _symbol_changed(self) -> None:
        if self._charts.activeSymbol == self._symbol:    # only the timeframe is another
            return
        self._symbol = self._charts.activeSymbol
        self._exits = {"stop": None, "target": None}     # prices of another symbol mean nothing here
        try:
            self._session.watch(self._symbol)
        except TradingError as exc:
            self.failed.emit(str(exc))
        self.refresh()

    def refresh(self) -> None:
        """Prices or settings changed."""
        self._show(self._exits)
        self.changed.emit()

    def _entry(self) -> float | None:
        quote = self._session.engine.quotes.get(self._symbol)
        return quote.to_open(self._side) if quote else None

    def _units(self, stop: float | None) -> int:
        size = self._sizes[self._mode]
        if self._mode == "risk":
            if stop is None:
                raise TradingError("A size in % risk needs a stop.")
            return self._session.engine.size_for_risk(self._symbol, self._side, size, stop)
        return round(size * LOT) if self._mode == "lots" else round(size)

    def _outcome(self, price: float, units: int) -> float:
        """Profit or loss in account money if this trade closed at `price`."""
        rate = self._session.engine.rate(self._session.data.symbols[self._symbol].quote)
        return (price - self._entry()) * self._side.sign * units * rate

    # ------------------------------------------------------------------ lines

    def _show(self, exits: dict[str, float | None]) -> None:
        entry, lines = self._entry(), []
        if entry is not None:
            for name, color in (("stop", "@negative"), ("target", "@positive")):
                if (price := exits[name]) is not None:
                    distance = pips(self._session, self._symbol, (price - entry) * self._side.sign)
                    lines.append(Line(name, price, f"New {name}  {distance}", color, "dotted", draggable=True))
        if lines:
            self._charts.set_lines(GROUP, self._symbol, lines)
        else:
            self._charts.clear_lines(GROUP)

    def dragged(self, line: str, price: float) -> None:
        self._show({**self._exits, line: price})

    def moved(self, line: str, price: float) -> None:
        self._exits[line] = price
        self.refresh()

    # ------------------------------------------------------------------ for QML

    @Property("QVariantMap", notify=changed)
    def view(self) -> dict[str, Any]:
        s = self._session
        out = {
            "symbol": self._symbol, "side": self._side.value, "mode": self._mode, "size": self._sizes[self._mode],
            "stop": "", "target": "", "bid": "", "ask": "", "entry": "", "sizeText": "", "risk": "", "reward": "",
            "ratio": "", "problem": "", "currency": s.spec.account.currency, "note": self._note}
        info, quote, entry = s.data.symbols.get(self._symbol), s.engine.quotes.get(self._symbol), self._entry()
        if info is None or quote is None or entry is None:
            return out | {"problem": "There is no price for this symbol yet."}
        stop, target = self._exits["stop"], self._exits["target"]
        out |= {"bid": price_text(info, quote.bid), "ask": price_text(info, quote.ask), "entry": price_text(info, entry),
                "stop": price_text(info, stop), "target": price_text(info, target)}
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
            digits, entry = self._session.data.symbols[self._symbol].digits, self._entry()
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

    @Slot(str, str)
    def setExit(self, name: str, text: str) -> None:
        """Type a price; an empty text removes it."""
        if not text.strip():
            self._exits[name] = None
        elif (value := read_number(text)) is not None and value > 0:
            self._exits[name] = round(value, self._session.data.symbols[self._symbol].digits)
        self.refresh()

    @Slot(str)
    def addExit(self, name: str) -> None:
        """Put it at a distance that suits the selected chart, ready to drag."""
        entry = self._entry()
        if entry is None:
            return
        digits, room = self._session.data.symbols[self._symbol].digits, self._room()
        away = -room if name == "stop" else 2 * room
        self._exits[name] = round(entry + away * self._side.sign, digits)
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
            units = self._units(self._exits["stop"])
            with self._session.trading(self._symbol) as engine:
                engine.open_trade(self._symbol, self._side, units, stop=self._exits["stop"],
                                  target=self._exits["target"], note=self._note.strip())
        except TradingError as exc:
            self.failed.emit(str(exc))
            return
        self._exits, self._note = {"stop": None, "target": None}, ""
        self.refresh()
