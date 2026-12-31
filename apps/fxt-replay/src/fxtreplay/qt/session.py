"""An open session in QML: its charts, player and ticket, its trades and orders, and their lines on the charts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from fxtcharts import ChartModel, Line, Marker

from ..app import ReplayApp
from ..sessions import ReplaySession, SessionSpec
from ..trading import Kind, Order, Reason, Trade, TradeEngine, TradingError
from .library import Library
from .player import Player
from .review import REASONS, Review
from .text import (
    distance_text, distance_value, event_text, lots_text, money, price_text, read_number, read_units, size_text,
    symbol_name,
)
from .ticket import GROUP, Ticket


def _units(item: Trade | Order) -> int:
    return item.open_units if isinstance(item, Trade) else item.units


def _banked(session: ReplaySession, t: Trade) -> str:
    """What was closed of a trade that is still open."""
    if not t.closes:
        return ""
    return f"{size_text(session, t.symbol, t.units - t.open_units)} closed, {money(sum(c.profit - c.commission for c in t.closes), signed=True)}"


class SessionBridge(QObject):
    changed = Signal()                       # prices or trades
    tradesChanged = Signal()                 # which trades and orders there are
    noteAsked = Signal()
    message = Signal(str)
    problem = Signal(str)                    # something went wrong, or was refused
    noted = Signal(str)                      # only for the list of messages
    fetchingChanged = Signal()

    def __init__(self, session: ReplaySession, replay: ReplayApp, parent: QObject):
        super().__init__(parent)
        self._session = session
        self._charts = ChartModel(session.feed, layout=session.file.layout, start=session.spec.start_layout(),
                                  parent=self)
        self._player = Player(session, self._charts, self)
        self._ticket = Ticket(session, self._charts, self)
        self._drawn: dict[str, tuple] = {}   # chart group -> what was sent, to send only what's new
        self._open_ids: list[int] = []
        self._closed_ids: list[int] = []
        self._order_ids: list[int] = []
        self._seen = session.engine.next_id      # events from here on are news
        self._asked: dict[str, Any] = {}         # the change that the note box is about
        self._warned = session.warning           # HomeBridge shows this one, once the screen is there
        self._review = Review(session, self._charts, self)
        self._library = Library(replay, session, self._charts, self)
        self._library.noted.connect(self.noted)
        self._library.problem.connect(self.problem)
        self._library.changed.connect(self.fetchingChanged)
        self._library.changed.connect(self._ticket.refresh)
        self._ticket.failed.connect(self.problem)
        self._review.message.connect(self.message)
        self._review.problem.connect(self.problem)
        self._charts.lineClicked.connect(self._line_clicked)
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

    @property
    def spec(self) -> SessionSpec:
        return self._session.spec

    def restartCharts(self) -> None:
        self._player.pause()
        self._library.list()                 # there may be new sources
        self._charts.restart()

    def shut(self) -> None:
        self._library.shut()
        self._charts.layoutChanged.disconnect(self._session.file.save_layout)
        self._charts.close()
        self._session.close()

    @Property(str, notify=fetchingChanged)
    def fetching(self) -> str:
        return self._library.text

    # ------------------------------------------------------------------ following the engine

    def _refresh(self, first: bool = False) -> None:
        engine = self._session.engine
        open_ids, closed = [t.id for t in engine.open_trades], engine.closed_trades
        closed_ids = [t.id for t in closed]
        order_ids = [o.id for o in engine.orders]
        if news := self._news():
            self.message.emit("\n".join(news))
        if self._asked and all(e.seq != self._asked["seq"] for e in reversed(engine.events)):
            self._ask({})                        # that change was undone
        lists_changed = (first or open_ids != self._open_ids or closed_ids != self._closed_ids
                         or order_ids != self._order_ids)
        self._open_ids, self._closed_ids, self._order_ids = open_ids, closed_ids, order_ids
        self._draw()
        if lists_changed:
            self.tradesChanged.emit()
        self.changed.emit()
        self._ticket.refresh()
        self._review.refresh()
        if self._session.warning and self._session.warning != self._warned:
            self._warned = self._session.warning
            self.problem.emit(self._warned)

    def _news(self) -> list[str]:
        """What the market did to trades and orders since the last look."""
        engine, out, first = self._session.engine, [], self._seen
        self._seen = engine.next_id
        for e in reversed(engine.events):
            if e.seq < first:
                break
            if e.kind is Kind.TRADE_OPENED and e.order is not None:
                t = engine.trade(e.trade)
                out.append(f"{symbol_name(t.symbol)} {t.side} order filled at "
                           f"{price_text(self._session.data.symbols[t.symbol], t.price)}")
            elif e.kind is Kind.TRADE_CLOSED and e.new["reason"] != Reason.USER:
                t = engine.trade(e.trade)
                out.append(f"{symbol_name(t.symbol)} {t.side} closed at its {REASONS[Reason(e.new['reason'])]}: "
                           f"{money(t.realized, signed=True)}")
            elif e.kind is Kind.ORDER_CANCELLED and e.new["reason"] != "user":
                out.append(f"{event_text(self._session, e)}: there was an open trade in the other direction")
        return out[::-1]

    def _at(self, item: Trade | Order, price: float) -> float:
        """What the open part earns if it closes at `price`, before commission."""
        engine = self._session.engine
        rate = engine.rate(engine.instruments[item.symbol].quote)
        return (price - item.price) * item.side.sign * _units(item) * rate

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
        for o in engine.orders:
            wanted.add(f"order-{o.id}")
            self._draw_order(o)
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
        entry = Line("entry", t.price, f"{t.side.capitalize()} {size_text(self._session, t.symbol, t.open_units)}  {profit}", "@accent")
        self._put(f"trade-{t.id}", t.symbol, [entry, *self._exits(t)], self._markers(t))

    def _draw_order(self, o: Order) -> None:
        entry = Line("entry", o.price, f"{o.side.capitalize()} {o.type} {size_text(self._session, o.symbol, o.units)}", "@accent", "dashed",
                     draggable=True)
        self._put(f"order-{o.id}", o.symbol, [entry, *self._exits(o)], [])

    def _exits(self, item: Trade | Order) -> list[Line]:
        lines = []
        for name, color in (("stop", "@negative"), ("target", "@positive")):
            price = getattr(item, name)
            if price is not None:
                away = distance_text(self._session, item.symbol, (price - item.price) * item.side.sign)
                label = "Trailing stop" if name == "stop" and item.trail is not None else name.capitalize()
                lines.append(Line(name, price, f"{label}  {away}  {money(self._at(item, price), signed=True)}",
                                  color, "dashed", draggable=True))
        return lines

    def _markers(self, t: Trade) -> list[Marker]:
        def seconds(at: int, by_hand: bool) -> int:
            return at // 1000 - (1 if by_hand else 0)    # by hand it's the end of a bar, not the start of the next
        out = [Marker(f"{t.id}-in", seconds(t.at, t.order is None), t.price, "up" if t.side.sign > 0 else "down")]
        for n, c in enumerate(t.closes):
            out.append(Marker(f"{t.id}-out-{n}", seconds(c.at, c.reason is Reason.USER), c.price, "cross",
                              "@positive" if c.profit >= 0 else "@negative"))
        return out

    def _item_of(self, group: str) -> Trade | Order | None:
        kind, _, number = group.partition("-")
        items = {"trade": self._session.engine.open_trades, "order": self._session.engine.orders}.get(kind, [])
        return next((i for i in items if str(i.id) == number), None)

    def _moved_to(self, item: Trade | Order, line: str, price: float) -> dict[str, float]:
        """What dragging a line changes. An order's stop and target go along with its price."""
        if line != "entry":
            return {line: price}
        digits = self._session.data.symbols[item.symbol].digits
        price = round(price, digits)
        by = price - item.price
        return {"price": price} | {k: round(p + by, digits) for k in ("stop", "target")
                                   if (p := getattr(item, k)) is not None}

    def _line_dragged(self, group: str, line: str, price: float) -> None:
        if group == GROUP:
            self._ticket.dragged(line, price)
        elif (item := self._item_of(group)) is not None:                   # nothing is changed yet
            shown = replace(item, **self._moved_to(item, line, price))
            self._draw_trade(shown) if isinstance(item, Trade) else self._draw_order(shown)

    def _line_clicked(self, group: str, line: str) -> None:
        if isinstance(item := self._item_of(group), Trade):
            self._review.openTrade(item.id)

    def _line_moved(self, group: str, line: str, price: float) -> None:
        if group == GROUP:
            self._ticket.moved(line, price)
        elif (item := self._item_of(group)) is not None:
            self._change(item, **self._moved_to(item, line, price))

    # ------------------------------------------------------------------ trades and orders

    def _change(self, item: Trade | Order, **new: Any) -> None:
        change = TradeEngine.change_trade if isinstance(item, Trade) else TradeEngine.change_order
        self._do(item, lambda engine: change(engine, item.id, **new))

    def _do(self, item: Trade | Order, action: Callable[[TradeEngine], Any]) -> None:
        """Change something, and offer a note about it."""
        before = self._session.engine.next_id
        try:
            with self._session.trading(item.symbol) as engine:
                action(engine)
        except TradingError as exc:
            self.problem.emit(str(exc))
            self._refresh()                                                # a refused line goes back
            return
        event = self._session.engine.events[-1]
        if event.seq >= before:                                            # it wasn't that already
            self._ask({"seq": event.seq, "text": event_text(self._session, event)})

    @Slot(str, int, str, str)
    def setValue(self, kind: str, item_id: int, name: str, text: str) -> None:
        """Type a new value for a "trade" or "order": its price, stop or target, "trail" in its market's distance, or "units" in
        lots. An empty text removes a stop, target or trail."""
        if (item := self._item_of(f"{kind}-{item_id}")) is None:
            return
        value = read_units(self._session, item.symbol, text) if name == "units" else read_number(text)
        if value is None and (text.strip() or name in ("price", "units")):
            self.problem.emit("That isn't a size." if name == "units" else "That isn't a number.")
            self.changed.emit()                                            # the field shows the old value again
        elif name == "price":
            self._change(item, **self._moved_to(item, "entry", value))
        else:
            if name == "trail" and value is not None:
                value *= self._session.engine.instruments[item.symbol].pip
            self._change(item, **{name: value})

    @Slot(int)
    def cancelOrder(self, order_id: int) -> None:
        if (order := self._item_of(f"order-{order_id}")) is not None:
            self._do(order, lambda engine: engine.cancel_order(order_id))

    @Slot(int, str, result="QVariantMap")
    def closing(self, trade_id: int, lots: str) -> dict[str, Any]:
        """What closing this much of a trade would do. A size that isn't one gives a `problem`."""
        if (t := self._item_of(f"trade-{trade_id}")) is None:
            return {"problem": "This trade is already closed.", "all": True, "size": "", "profit": ""}
        units = read_units(self._session, t.symbol, lots)
        out = {"problem": "", "all": units == t.open_units, "size": "", "profit": ""}
        if units is None or units <= 0:
            return out | {"problem": "Type a size in lots."}
        if units > t.open_units:
            return out | {"problem": f"Only {size_text(self._session, t.symbol, t.open_units)} are open."}
        if why := self._session.closed(t.symbol):
            return out | {"problem": why}
        profit = self._session.engine.profit_of(t) * units / t.open_units
        return out | {"size": size_text(self._session, t.symbol, units), "profit": money(profit, signed=True)}

    @Slot(int, int, result=str)
    def lotsOf(self, trade_id: int, percent: int) -> str:
        """Part of what is open, as text for the size field; whole hundredths of a lot where that is possible."""
        if (t := self._item_of(f"trade-{trade_id}")) is None:
            return ""
        step = self._session.engine.instruments[t.symbol].lot_size / 100
        units = t.open_units * percent / 100
        whole = round(round(units / step) * step)
        return lots_text(self._session, t.symbol, whole if t.open_units % step == 0 and 0 < whole else round(units))

    @Slot(int, str, str, result=str)
    def closeTrade(self, trade_id: int, lots: str, note: str) -> str:
        if problem := self.closing(trade_id, lots)["problem"]:
            return problem
        try:
            symbol = self._session.engine.trade(trade_id).symbol
            with self._session.trading(symbol) as engine:
                engine.close_trade(trade_id, read_units(self._session, symbol, lots), note=note.strip())
        except TradingError as exc:
            return str(exc)
        return ""

    # ------------------------------------------------------------------ the note box

    def _ask(self, about: dict[str, Any]) -> None:
        self._asked = about
        self.noteAsked.emit()

    @Property("QVariantMap", notify=noteAsked)
    def noteBox(self) -> dict[str, Any]:
        """The last change made by hand, as `seq` and `text`, while a note about it can be added."""
        return self._asked

    @Slot(int, str)
    def answerNote(self, seq: int, note: str) -> None:
        """Save the note, if there is one, and close the box, unless it is about a newer change by now."""
        if note.strip():
            try:
                with self._session.trading() as engine:
                    engine.set_note(seq, note.strip())
            except TradingError as exc:
                self.problem.emit(str(exc))
        if self._asked.get("seq") == seq:
            self._ask({})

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

    @Property(QObject, constant=True)
    def review(self) -> QObject:
        return self._review

    @Property(str, constant=True)
    def slug(self) -> str:
        return self._session.spec.slug

    @Property(str, constant=True)
    def name(self) -> str:
        return self._session.spec.name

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

    @Property("QVariantList", notify=tradesChanged)
    def orderIds(self) -> list:
        return self._order_ids

    @Property("QVariantMap", notify=changed)
    def orders(self) -> dict[str, Any]:
        out = {}
        for o in self._session.engine.orders:
            info = self._session.data.symbols[o.symbol]
            now = self._session.engine.quotes.get(o.symbol)
            away = distance_text(self._session, o.symbol, o.price - now.to_open(o.side)) if now else ""
            out[str(o.id)] = {
                "distanceName": self._session.engine.instruments[o.symbol].distance_name,
                "symbol": symbol_name(o.symbol), "side": o.side.value, "type": o.type.value, "away": away,
                "units": lots_text(self._session, o.symbol, o.units), "price": price_text(info, o.price), "stop": price_text(info, o.stop),
                "target": price_text(info, o.target), "trail": distance_value(self._session, o.symbol, o.trail)}
        return out

    @Property("QVariantMap", notify=changed)
    def openTrades(self) -> dict[str, Any]:
        out, engine = {}, self._session.engine
        for t in engine.open_trades:
            info, profit = self._session.data.symbols[t.symbol], engine.profit_of(t)
            now = engine.quote(t.symbol).to_close(t.side)
            out[str(t.id)] = {
                "id": t.id, "symbol": symbol_name(t.symbol), "side": t.side.value, "size": size_text(self._session, t.symbol, t.open_units),
                "entry": price_text(info, t.price), "now": price_text(info, now),
                "distanceName": engine.instruments[t.symbol].distance_name,
                "distance": distance_text(self._session, t.symbol, (now - t.price) * t.side.sign),
                "stop": price_text(info, t.stop), "target": price_text(info, t.target),
                "trail": distance_value(self._session, t.symbol, t.trail), "banked": _banked(self._session, t),
                "profit": money(profit, signed=True), "sign": (profit > 0) - (profit < 0)}
        return out

    @Property("QVariantList", notify=tradesChanged)
    def closedTrades(self) -> list:
        """The latest ones first."""
        out = []
        for t in reversed(self._session.engine.closed_trades[-5:]):
            last = t.closes[-1]
            out.append({"id": t.id, "symbol": symbol_name(t.symbol), "side": t.side.value, "size": size_text(self._session, t.symbol, t.units),
                        "reason": REASONS[last.reason] + (", ambiguous" if t.ambiguous else ""),
                        "at": f"{datetime.fromtimestamp(last.at / 1000, UTC):%d %b %H:%M}",
                        "profit": money(t.realized, signed=True), "sign": (t.realized > 0) - (t.realized < 0)})
        return out

    @Property(str, notify=tradesChanged)
    def closedSummary(self) -> str:
        s = self._session.engine.closed_stats()
        return "" if not s.trades else f"{s.trades} closed, {s.win_rate:.0%} won, {money(s.profit, signed=True)}"
