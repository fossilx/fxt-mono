"""Looking back: the list of closed trades with its statistics, and one trade with its history, notes and tags."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from fxtcharts import ChartModel, Line

from ..sessions import ReplaySession
from ..trading import Event, Kind, Reason, Trade, TradingError, closed_stats, r_multiple
from .text import distance_text, duration_text, history_text, money, price_text, size_text, symbol_name, time_text

GROUP = "chosen"
REASONS = {Reason.USER: "closed", Reason.STOP: "stop", Reason.TARGET: "target"}
NOT_SHOWN = {
    "symbol": "No chart shows this symbol. Give one of them the symbol to see the trade on it.",
    "far": "This trade is too far back for the timeframes of its charts. Choose a higher one.",
}


class Review(QObject):
    viewChanged = Signal()
    listChanged = Signal()
    tradeChanged = Signal()                  # its figures: every step while it is open
    historyChanged = Signal()                # its events, notes and tags
    message = Signal(str)
    problem = Signal(str)

    def __init__(self, session: ReplaySession, charts: ChartModel, parent: QObject):
        super().__init__(parent)
        self._session = session
        self._charts = charts
        self._views: list[str] = []          # where "back" goes: none is the normal sidebar
        self._id = 0
        self._filter = ""
        self._revision = -1
        self._drawn: list[Line] = []
        self._scrolled = False
        charts.rangeShown.connect(self._shown)

    # ------------------------------------------------------------------ following the session

    def refresh(self) -> None:
        """Prices, trades or notes changed."""
        if not self._views:
            return
        engine = self._session.engine
        news, self._revision = engine.revision != self._revision, engine.revision
        if news:
            self.listChanged.emit()
        if "trade" in self._views:
            if self._trade() is None:                    # undone by going back
                self._views.remove("trade")
                self._draw()
                self.viewChanged.emit()
            else:
                self.tradeChanged.emit()
                if news:
                    self.historyChanged.emit()
                    self._draw()

    def _trade(self) -> Trade | None:
        try:
            return self._session.engine.trade(self._id)
        except TradingError:
            return None

    # ------------------------------------------------------------------ which view

    @Property(str, notify=viewChanged)
    def view(self) -> str:
        """"" for the normal sidebar, "list" or "trade"."""
        return self._views[-1] if self._views else ""

    @Slot()
    def openList(self) -> None:
        self._go(["list"])

    @Slot(int)
    def openTrade(self, trade_id: int) -> None:
        self._id = trade_id
        if (trade := self._trade()) is None:
            return
        self._go([v for v in self._views if v == "list"] + ["trade"])
        if not trade.is_open:
            self.show()

    @Slot()
    def back(self) -> None:
        self._go(self._views[:-1])

    def _go(self, views: list[str]) -> None:
        self._views = views
        self._revision = self._session.engine.revision
        self.listChanged.emit()
        self.tradeChanged.emit()
        self.historyChanged.emit()
        self.viewChanged.emit()
        self._draw()
        if self._scrolled and "trade" not in views:
            self._scrolled = False
            self._charts.show_latest()

    # ------------------------------------------------------------------ on the charts

    @Slot()
    def show(self) -> None:
        """Scroll the charts to the trade."""
        if (t := self._trade()) is not None:
            end = self._session.engine.now if t.is_open else t.closes[-1].at
            self._scrolled = True
            self._charts.show_range(t.symbol, t.at // 1000, end // 1000)

    def _shown(self, problem: str) -> None:
        if problem and self.view == "trade":
            self.message.emit(NOT_SHOWN[problem])

    def _draw(self) -> None:
        """How the stop and target moved during the trade, which its own lines don't tell."""
        trade = self._trade() if self.view == "trade" else None
        lines = self._lines(trade) if trade else []
        if lines != self._drawn:
            self._drawn = lines
            self._charts.set_lines(GROUP, trade.symbol, lines) if lines else self._charts.clear_lines(GROUP)

    def _lines(self, t: Trade) -> list[Line]:
        end = self._session.engine.now if t.is_open else t.closes[-1].at
        lines = []
        if not t.is_open:
            lines.append(Line("entry", t.price, f"{t.side.capitalize()} {size_text(self._session, t.symbol, t.units)}", start=t.at // 1000,
                              end=end // 1000))
        for name, color in (("stop", "@negative"), ("target", "@positive")):
            values: list[tuple[int, float | None]] = []
            for e in self._session.engine.history(trade=t.id):
                if e.trade == t.id and name in e.new and e.kind is not Kind.TRADE_CLOSED:
                    values.append((t.at if e.kind is Kind.TRADE_OPENED else e.time, e.new[name]))
            for n, (at, price) in enumerate(values):
                last = n == len(values) - 1
                if price is None or last and t.is_open:  # an open trade already shows where they are now
                    continue
                until = end if last else values[n + 1][0]
                lines.append(Line(f"{name}-{n}", price, name.capitalize(), color, start=at // 1000,
                                  end=until // 1000, label=last))
        return lines

    # ------------------------------------------------------------------ the list

    @Property(str, notify=listChanged)
    def filter(self) -> str:
        return self._filter

    @Slot(str)
    def setFilter(self, text: str) -> None:
        self._filter = text
        self.listChanged.emit()

    def _about(self) -> tuple[dict[int, float | None], dict[int, str]]:
        """The first stop and all the notes of every trade."""
        stops, notes, trade_of = {}, {}, {}
        for e in self._session.engine.events:
            if e.kind is Kind.TRADE_OPENED:
                stops[e.trade] = e.new["stop"]
                trade_of[e.order] = e.trade
        for e in self._session.engine.events:
            if e.note and (trade := e.trade or trade_of.get(e.order)):
                notes[trade] = notes.get(trade, "") + " " + e.note
        return stops, notes

    def _found(self) -> tuple[list[Trade], dict[int, float | None]]:
        """Closed trades that have every word of the filter somewhere."""
        stops, notes = self._about()
        words = self._filter.lower().split()

        def text(t: Trade) -> str:
            result = "win" if t.realized > 0 else "loss" if t.realized < 0 else "even"
            return " ".join((symbol_name(t.symbol), t.side, result, REASONS[t.closes[-1].reason],
                             "ambiguous" if t.ambiguous else "", *t.tags, notes.get(t.id, ""))).lower()

        trades = self._session.engine.closed_trades
        return [t for t in trades if not words or all(w in text(t) for w in words)], stops

    @Property("QVariantList", notify=listChanged)
    def trades(self) -> list:
        """The latest ones first."""
        if self.view != "list":
            return []
        trades, stops = self._found()
        out = []
        for t in reversed(trades):
            r = r_multiple(t, stops[t.id])
            out.append({"id": t.id, "symbol": symbol_name(t.symbol), "side": t.side.value, "at": time_text(t.closes[-1].at),
                        "size": size_text(self._session, t.symbol, t.units), "reason": REASONS[t.closes[-1].reason], "tags": ", ".join(t.tags),
                        "r": "" if r is None else f"{r:+.2f} R",
                        "profit": money(t.realized, signed=True), "sign": (t.realized > 0) - (t.realized < 0)})
        return out

    @Property("QVariantList", notify=listChanged)
    def stats(self) -> list:
        """Rows of label, value and sign, about the trades in the list."""
        if self.view != "list":
            return []
        trades, stops = self._found()
        s = closed_stats(trades)
        if not s.trades:
            return []
        rs = [r for t in trades if (r := r_multiple(t, stops[t.id])) is not None]
        held = sum(t.closes[-1].at - t.at for t in trades) // len(trades)
        rows = [("Trades", str(s.trades), 0), ("Won", f"{s.wins} ({s.win_rate:.0%})", 0), ("Lost", str(s.losses), 0),
                ("Result", money(s.profit, signed=True), s.profit),
                ("Average per trade", money(s.expectancy, signed=True), s.expectancy)]
        if s.average_win is not None:
            rows.append(("Average win", money(s.average_win, signed=True), 1))
        if s.average_loss is not None:
            rows.append(("Average loss", money(s.average_loss, signed=True), -1))
        if s.profit_factor is not None:
            rows.append(("Profit factor", f"{s.profit_factor:.2f}", 0))
        if rs:
            rows.append(("Average R", f"{sum(rs) / len(rs):+.2f}", sum(rs)))
        rows += [("Largest drawdown", money(s.largest_drawdown), 0), ("Average time held", duration_text(held), 0)]
        if s.commission:
            rows.append(("Commission", money(s.commission), 0))
        if s.ambiguous:
            rows.append(("Ambiguous", str(s.ambiguous), 0))
        return [{"label": a, "value": b, "sign": (c > 0) - (c < 0)} for a, b, c in rows]

    # ------------------------------------------------------------------ one trade

    @Property("QVariantMap", notify=tradeChanged)
    def trade(self) -> dict[str, Any]:
        t = self._trade() if self.view == "trade" else None
        if t is None:
            return {}
        engine, info = self._session.engine, self._session.data.symbols[t.symbol]
        opening = next(e for e in engine.history(trade=t.id) if e.kind is Kind.TRADE_OPENED)
        first_stop = opening.new["stop"]
        rows = [("Opened", time_text(t.at)), ("Entry", price_text(info, t.price))]
        if t.is_open:
            profit = engine.profit_of(t) + t.realized
            now = engine.quote(t.symbol).to_close(t.side)
            rows += [("Price now", price_text(info, now)), ("Open for", duration_text(engine.now - t.at))]
        else:
            profit, closed = t.realized, sum(c.units for c in t.closes)
            exit_price = sum(c.price * c.units for c in t.closes) / closed
            rows += [("Closed", time_text(t.closes[-1].at)),
                     ("Average exit" if len(t.closes) > 1 else "Exit", price_text(info, exit_price)),
                     ("Distance", distance_text(self._session, t.symbol, (exit_price - t.price) * t.side.sign)),
                     ("Held for", duration_text(t.closes[-1].at - t.at))]
            if (r := r_multiple(t, first_stop)) is not None:
                rows.append(("Result / first risk", f"{r:+.2f} R"))
        if first_stop is not None:
            rows.append(("First stop", price_text(info, first_stop)))
        if commission := t.commission + sum(c.commission for c in t.closes):
            rows.append(("Commission", money(commission)))
        return {"id": t.id, "symbol": symbol_name(t.symbol), "side": t.side.value, "size": size_text(self._session, t.symbol, t.units),
                "open": t.is_open, "ambiguous": t.ambiguous, "profit": money(profit, signed=True),
                "sign": (profit > 0) - (profit < 0), "rows": [{"label": a, "value": b} for a, b in rows]}

    @Property(str, notify=historyChanged)
    def tags(self) -> str:
        t = self._trade() if self.view == "trade" else None
        return ", ".join(t.tags) if t else ""

    @Property("QVariantList", notify=historyChanged)
    def history(self) -> list:
        """What happened to the trade, and to the order it came from. Moves of a trailing stop in a row are one line."""
        t = self._trade() if self.view == "trade" else None
        out: list[dict[str, Any]] = []
        moves = 0
        for e in self._session.engine.history(trade=t.id) if t else ():
            if e.kind is Kind.NOTE and not e.note:       # a note that was emptied
                continue
            row = {"seq": e.seq, "at": time_text(self._when(t, e)), "text": history_text(self._session, t.symbol, e),
                   "note": e.note}
            moves = moves + 1 if e.kind is Kind.TRADE_TRAILED else 0
            if moves > 1:
                row["text"] += f" ({moves} moves)"
                out[-1] = row
            else:
                out.append(row)
        return out

    @staticmethod
    def _when(t: Trade, e: Event) -> int:
        """In the market, for a fill; else when it was done."""
        return e.new["at"] if e.kind in (Kind.TRADE_OPENED, Kind.TRADE_CLOSED) else e.time

    def _do(self, action: Callable[[Any], Any]) -> None:
        try:
            with self._session.trading() as engine:
                action(engine)
        except TradingError as exc:
            self.problem.emit(str(exc))

    @Slot(int, str)
    def setNote(self, seq: int, note: str) -> None:
        self._do(lambda engine: engine.set_note(seq, note.strip()))

    @Slot(str)
    def addNote(self, note: str) -> None:
        if note.strip():
            self._do(lambda engine: engine.add_note(self._id, note.strip()))

    @Slot(str)
    def setTags(self, text: str) -> None:
        """Type them with commas between."""
        tags = list(dict.fromkeys(tag for part in text.split(",") if (tag := " ".join(part.split()))))
        if (trade := self._trade()) is not None and tags != list(trade.tags):
            self._do(lambda engine: engine.set_tags(tags, trade=self._id))
        else:
            self.historyChanged.emit()                   # the field shows what counts
