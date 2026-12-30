"""How the screens write prices, sizes and money."""

from __future__ import annotations

import math
from datetime import UTC, datetime

from ..sessions import ReplaySession
from ..sources import SymbolInfo
from ..trading import Event, Instrument, Kind


def price_text(info: SymbolInfo, price: float | None) -> str:
    return "" if price is None else f"{price:.{info.digits}f}"


def money(value: float, *, signed: bool = False) -> str:
    text = f"{abs(value):,.2f}"
    if text == "0.00":
        return text
    return ("-" if value < 0 else "+" if signed else "") + text


def _instrument(session: ReplaySession, symbol: str) -> Instrument:
    return session.engine.instruments[symbol]


def size_text(session: ReplaySession, symbol: str, units: int) -> str:
    """0.15 lots, or 2,500 units where lots would need more than two decimals."""
    i = _instrument(session, symbol)
    return f"{units:,} {i.market.unit}" if 100 * units % i.lot_size else f"{units / i.lot_size:g} lots"


def distance_text(session: ReplaySession, symbol: str, distance: float) -> str:
    """"+12.5 pips"."""
    i = _instrument(session, symbol)
    return f"{distance / i.pip:+.{i.market.decimals(i)}f} {i.distance_name}"


def distance_value(session: ReplaySession, symbol: str, distance: float | None) -> str:
    """A distance as the user types it, without a sign or unit."""
    if distance is None:
        return ""
    i = _instrument(session, symbol)
    text = f"{distance / i.pip:.{i.market.decimals(i)}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def lots_text(session: ReplaySession, symbol: str, units: int) -> str:
    return f"{units / _instrument(session, symbol).lot_size:.10g}"


def read_units(session: ReplaySession, symbol: str, text: str) -> int | None:
    """A size typed in lots."""
    lots = read_number(text)
    return None if lots is None or lots <= 0 else round(lots * _instrument(session, symbol).lot_size)


def read_number(text: str) -> float | None:
    """What the user typed; None if it isn't a number."""
    text = text.strip().replace(" ", "")
    if "," in text and "." not in text and text.count(",") == 1 and len(text.split(",")[1]) != 3:
        text = text.replace(",", ".")                    # 0,5
    try:
        value = float(text.replace(",", ""))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def symbol_name(symbol_id: str) -> str:
    """Without its source. Trades are all on one."""
    return symbol_id.rpartition(":")[2]


def _trail_text(session: ReplaySession, symbol: str, distance: float) -> str:
    return f"{distance_value(session, symbol, distance)} {_instrument(session, symbol).distance_name}"


def _changed(session: ReplaySession, symbol: str, new: dict) -> str:
    """"stop to 1.08200, target removed"."""
    if "price" in new:                                   # its stop and target went along
        return f"moved to {price_text(session.data.symbols[symbol], new['price'])}"
    parts = []
    for name, value in new.items():
        if value is None:
            parts.append("trailing off" if name == "trail" else f"{name} removed")
        elif name == "units":
            parts.append(f"size to {size_text(session, symbol, value)}")
        elif name == "trail":
            parts.append(f"trailing by {_trail_text(session, symbol, value)}")
        else:
            parts.append(f"{name} to {price_text(session.data.symbols[symbol], value)}")
    return ", ".join(parts)


def event_text(session: ReplaySession, event: Event) -> str:
    """One line for the list of what a rewind would undo, and for the note box."""
    if event.trade is not None:
        t = session.engine.trade(event.trade)
        symbol, item = t.symbol, f"{symbol_name(t.symbol)} {t.side}"
    else:
        o = next(e.new for e in session.engine.history(order=event.order) if e.kind is Kind.ORDER_PLACED)
        symbol, item = o["symbol"], f"{symbol_name(o['symbol'])} {o['side']} {o['type']} order"
    if event.kind in (Kind.TRADE_CHANGED, Kind.ORDER_CHANGED):
        item += ":"
    return f"{item} {_what(session, symbol, event)}"


def _what(session: ReplaySession, symbol: str, event: Event) -> str:
    new = event.new
    match event.kind:
        case Kind.TRADE_OPENED:
            return f"opened, {size_text(session, symbol, new['units'])}" + (" (its order was filled)" if event.order else "")
        case Kind.TRADE_CLOSED:
            what = {"stop": "closed at its stop", "target": "closed at its target"}.get(new["reason"], "closed")
            units = session.engine.trade(event.trade).units
            return what + (f", {size_text(session, symbol, new['units'])} of {size_text(session, symbol, units)}" if new["units"] < units else "")
        case Kind.TRADE_CHANGED | Kind.ORDER_CHANGED:
            return _changed(session, symbol, new)
        case Kind.TRADE_TRAILED:
            return f"stop trailed to {price_text(session.data.symbols[symbol], new['stop'])}"
        case Kind.ORDER_PLACED:
            return "placed"
        case Kind.ORDER_CANCELLED:
            return "cancelled"
        case Kind.TAGS:
            return "tags: " + (", ".join(new["tags"]) or "none")
    return "note added"


def history_text(session: ReplaySession, symbol: str, event: Event) -> str:
    """One line in the history of a trade, where it is clear which trade it is about."""
    info, new = session.data.symbols[symbol], event.new
    if event.kind is Kind.NOTE:
        return "Note"
    what = _what(session, symbol, event)
    if event.kind is Kind.ORDER_PLACED:
        what = f"{new['side']} {new['type']} order placed, {size_text(session, symbol, new['units'])}"
    if event.kind in (Kind.ORDER_PLACED, Kind.TRADE_OPENED):
        what += f" at {price_text(info, new['price'])}"
        what += "".join(f", {k} {price_text(info, new[k])}" for k in ("stop", "target") if new[k] is not None)
        if new["trail"] is not None:
            what += f", trailing by {_trail_text(session, symbol, new['trail'])}"
    elif event.kind is Kind.TRADE_CLOSED:
        what += f" at {price_text(info, new['price'])}, {money(new['profit'], signed=True)}"
    return what[0].upper() + what[1:]


def time_text(ms: int) -> str:
    return f"{datetime.fromtimestamp(ms / 1000, UTC):%a %d %b %Y %H:%M}"


def duration_text(ms: int) -> str:
    minutes = ms // 60_000
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    parts = [f"{n} {unit}" for n, unit in ((days, "d"), (hours, "h"), (minutes, "min")) if n]
    return " ".join(parts[:2]) or "under a minute"
