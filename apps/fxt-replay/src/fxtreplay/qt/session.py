"""An open session in QML: its charts, player and ticket, its trades, and their lines on the charts."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from fxtcharts import ChartModel, Line, Marker

from ..sessions import ReplaySession
from ..trading import Reason, Trade, TradingError
from .player import Player
from .text import event_text, money, pips, price_text, read_number, size_text
from .ticket import GROUP, Ticket

REASONS = {Reason.USER: "closed", Reason.STOP: "stop", Reason.TARGET: "target"}


class SessionBridge(QObject):
    changed = Signal()                       # prices or trades
    tradesChanged = Signal()                 # which trades are open or closed
    message = Signal(str)

    def __init__(self, session: ReplaySession, parent: QObject):
        super().__init__(parent)
        self._session = session
        self._charts = ChartModel(session.feed, layout=session.file.layout, start=session.spec.start_layout(),
                                  parent=self)
        self._player = Player(session, self._charts, self)
        self._ticket = Ticket(session, self._charts, self)
        self._drawn: dict[str, tuple] = {}   # chart group -> what was sent, to send only what's new
        self._open_ids: list[int] = []
        self._closed_ids: list[int] = []
        self._warned: str | None = None
        self._ticket.failed.connect(self.message)
        self._charts.layoutChanged.connect(session.file.save_layout)
        self._charts.lineDragged.connect(self._line_dragged)
        self._charts.lineMoved.connect(self._line_moved)
        for keys, label, action in (("shift+arrowright", "Forward one step", self._player.stepForward),
                                    ("shift+arrowleft", "Back one step", self._player.stepBack),
                                    ("shift+arrowdown", "Play or pause", self._player.togglePlay)):
            self._charts.add_shortcut(keys, label, action, "Replay")
        session.listen(self._refresh)
        self._closed_ids = [t.id for t in session.engine.closed_trades]     # nothing to announce for these
        self._refresh(first=True)

    def shut(self) -> None:
        self._charts.layoutChanged.disconnect(self._session.file.save_layout)
        self._charts.close()
        self._session.close()

    # ------------------------------------------------------------------ following the engine

    def _refresh(self, first: bool = False) -> None:
        engine = self._session.engine
        open_ids, closed = [t.id for t in engine.open_trades], engine.closed_trades
        closed_ids = [t.id for t in closed]
        before = set(self._closed_ids)
        for t in closed:
            if t.id not in before and t.closes[-1].reason is not Reason.USER:
                self.message.emit(f"{t.symbol} {t.side} closed at its {REASONS[t.closes[-1].reason]}: "
                                  f"{money(t.realized, signed=True)}")
        lists_changed = first or open_ids != self._open_ids or closed_ids != self._closed_ids
        self._open_ids, self._closed_ids = open_ids, closed_ids
        self._draw()
        if lists_changed:
            self.tradesChanged.emit()
        self.changed.emit()
        self._ticket.refresh()
        if self._session.warning and self._session.warning != self._warned:
            self._warned = self._session.warning
            self.message.emit(f"{self._warned} Fills use the bars instead.")

    def _at(self, trade: Trade, price: float) -> float:
        """What the open part earns if it closes at `price`, before commission."""
        engine = self._session.engine
        rate = engine.rate(engine.instruments[trade.symbol].quote)
        return (price - trade.price) * trade.side.sign * trade.open_units * rate

    # ------------------------------------------------------------------ lines

    def _put(self, name: str, symbol: str, lines: list[Line], markers: list[Marker]) -> None:
        content = (symbol, tuple(lines), tuple(markers))
        if self._drawn.get(name) != content:
            self._drawn[name] = content
            self._charts.set_lines(name, symbol, lines, markers)

    def _draw(self) -> None:
        engine, wanted = self._session.engine, set()
        for t in engine.open_trades:
            wanted.add(f"trade-{t.id}")
            self._draw_trade(t)
        done: dict[str, list[Marker]] = {}
        for t in engine.closed_trades:
            done.setdefault(t.symbol, []).extend(self._markers(t))
        for symbol, markers in done.items():
            wanted.add(f"closed-{symbol}")
            self._put(f"closed-{symbol}", symbol, [], markers)
        for name in self._drawn.keys() - wanted:
            del self._drawn[name]
            self._charts.clear_lines(name)

    def _draw_trade(self, t: Trade) -> None:
        profit = money(self._session.engine.profit_of(t), signed=True)
        lines = [Line("entry", t.price, f"{t.side.capitalize()} {size_text(t.open_units)}  {profit}", "@accent")]
        for name, color in (("stop", "@negative"), ("target", "@positive")):
            price = getattr(t, name)
            if price is not None:
                away = pips(self._session, t.symbol, (price - t.price) * t.side.sign)
                lines.append(Line(name, price, f"{name.capitalize()}  {away}  {money(self._at(t, price), signed=True)}",
                                  color, "dashed", draggable=True))
        self._put(f"trade-{t.id}", t.symbol, lines, self._markers(t))

    def _markers(self, t: Trade) -> list[Marker]:
        def seconds(at: int, by_hand: bool) -> int:
            return at // 1000 - (1 if by_hand else 0)    # by hand it's the end of a bar, not the start of the next
        out = [Marker(f"{t.id}-in", seconds(t.at, t.order is None), t.price, "up" if t.side.sign > 0 else "down")]
        for n, c in enumerate(t.closes):
            out.append(Marker(f"{t.id}-out-{n}", seconds(c.at, c.reason is Reason.USER), c.price, "cross",
                              "@positive" if c.profit >= 0 else "@negative"))
        return out

    def _trade_of(self, group: str) -> Trade | None:
        if not group.startswith("trade-"):
            return None
        return next((t for t in self._session.engine.open_trades if f"trade-{t.id}" == group), None)

    def _line_dragged(self, group: str, line: str, price: float) -> None:
        if group == GROUP:
            self._ticket.dragged(line, price)
        elif (trade := self._trade_of(group)) is not None:
            self._draw_trade(replace(trade, **{line: price}))              # only the text follows the mouse

    def _line_moved(self, group: str, line: str, price: float) -> None:
        if group == GROUP:
            self._ticket.moved(line, price)
        elif (trade := self._trade_of(group)) is not None:
            self._change(trade.id, line, price)

    # ------------------------------------------------------------------ trades

    def _change(self, trade_id: int, exit: str, price: float | None) -> None:
        try:
            symbol = self._session.engine.trade(trade_id).symbol
            with self._session.trading(symbol) as engine:
                engine.change_trade(trade_id, **{exit: price})
        except TradingError as exc:
            self.message.emit(str(exc))
            self._refresh()                                                # a refused line goes back

    @Slot(int, str, str)
    def setExit(self, trade_id: int, exit: str, text: str) -> None:
        """Type a new stop or target; an empty text removes it."""
        price = read_number(text)
        if text.strip() and price is None:
            self.message.emit("That isn't a price.")
            self.changed.emit()
        else:
            self._change(trade_id, exit, price)

    @Slot(int, str, result=str)
    def closeTrade(self, trade_id: int, note: str) -> str:
        try:
            symbol = self._session.engine.trade(trade_id).symbol
            with self._session.trading(symbol) as engine:
                engine.close_trade(trade_id, note=note.strip())
        except TradingError as exc:
            return str(exc)
        return ""

    @Slot(int, result="QVariantList")
    def undoneBy(self, clock: int) -> list:
        """What going back to `clock` would undo, newest first."""
        return [event_text(self._session, e) for e in reversed(self._session.undone_by(clock))]

    # ------------------------------------------------------------------ for QML

    @Property(QObject, constant=True)
    def charts(self) -> QObject:
        return self._charts

    @Property(QObject, constant=True)
    def player(self) -> QObject:
        return self._player

    @Property(QObject, constant=True)
    def ticket(self) -> QObject:
        return self._ticket

    @Property(str, constant=True)
    def name(self) -> str:
        return self._session.spec.name

    @Property(str, constant=True)
    def sourceName(self) -> str:
        return self._session.spec.source.name

    @Property("QVariantList", notify=changed)
    def account(self) -> list:
        """The rows of the Account panel."""
        try:
            s = self._session.engine.open_stats()
        except TradingError as exc:
            return [{"label": str(exc), "value": "", "sign": 0}]
        rows = [("Balance", money(s.balance), 0), ("Equity", money(s.equity), 0),
                ("Open profit", money(s.profit, signed=True), s.profit),
                ("Used margin", money(s.used_margin), 0), ("Free margin", money(s.free_margin), min(0.0, s.free_margin))]
        if s.margin_level is not None:
            rows.append(("Margin level", f"{s.margin_level:,.0f}%", 0))
        if s.trades:
            rows.append(("Lost if all stops hit", money(s.risk), 0))
        if s.without_stop:
            rows.append(("Trades without a stop", str(s.without_stop), -1))
        return [{"label": a, "value": b, "sign": (c > 0.004) - (c < -0.004)} for a, b, c in rows]

    @Property(str, constant=True)
    def currency(self) -> str:
        return self._session.spec.account.currency

    # The ids change only when a trade opens or closes, so rows (and a button being pressed) survive every step.
    @Property("QVariantList", notify=tradesChanged)
    def openIds(self) -> list:
        return self._open_ids

    @Property("QVariantMap", notify=changed)
    def openTrades(self) -> dict[str, Any]:
        out, engine = {}, self._session.engine
        for t in engine.open_trades:
            info, profit = self._session.data.symbols[t.symbol], engine.profit_of(t)
            now = engine.quote(t.symbol).to_close(t.side)
            out[str(t.id)] = {
                "id": t.id, "symbol": t.symbol, "side": t.side.value, "size": size_text(t.open_units),
                "entry": price_text(info, t.price), "now": price_text(info, now),
                "pips": pips(self._session, t.symbol, (now - t.price) * t.side.sign),
                "stop": price_text(info, t.stop), "target": price_text(info, t.target),
                "profit": money(profit, signed=True), "sign": (profit > 0) - (profit < 0)}
        return out

    @Property("QVariantList", notify=tradesChanged)
    def closedTrades(self) -> list:
        """The latest ones first."""
        out = []
        for t in reversed(self._session.engine.closed_trades[-50:]):
            last = t.closes[-1]
            out.append({"symbol": t.symbol, "side": t.side.value, "size": size_text(t.units),
                        "reason": REASONS[last.reason] + (", ambiguous" if t.ambiguous else ""),
                        "at": f"{datetime.fromtimestamp(last.at / 1000, UTC):%d %b %H:%M}",
                        "profit": money(t.realized, signed=True), "sign": (t.realized > 0) - (t.realized < 0)})
        return out

    @Property(str, notify=tradesChanged)
    def closedSummary(self) -> str:
        s = self._session.engine.closed_stats()
        return "" if not s.trades else f"{s.trades} closed, {s.win_rate:.0%} won, {money(s.profit, signed=True)}"
