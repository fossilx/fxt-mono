"""How the screens write prices, sizes and money."""

from __future__ import annotations

import math

from ..sessions import ReplaySession
from ..sources import SymbolInfo
from ..trading import LOT, Event, Kind


def price_text(info: SymbolInfo, price: float | None) -> str:
    return "" if price is None else f"{price:.{info.digits}f}"


def money(value: float, *, signed: bool = False) -> str:
    text = f"{abs(value):,.2f}"
    if text == "0.00":
        return text
    return ("-" if value < 0 else "+" if signed else "") + text


def size_text(units: int) -> str:
    """0.15 lots, or 2,500 units where lots would need more than two decimals."""
    return f"{units / LOT:g} lots" if units % (LOT // 100) == 0 else f"{units:,} units"


def pips(session: ReplaySession, symbol: str, distance: float) -> str:
    return f"{distance / session.engine.instruments[symbol].pip:+.1f} pips"


def pips_text(session: ReplaySession, symbol: str, distance: float | None) -> str:
    """A distance as the user types it, without a sign or unit."""
    return "" if distance is None else f"{distance / session.engine.instruments[symbol].pip:.1f}".removesuffix(".0")


def lots_text(units: int) -> str:
    return f"{units / LOT:.10g}"


def read_units(text: str) -> int | None:
    """A size typed in lots."""
    lots = read_number(text)
    return None if lots is None or lots <= 0 else round(lots * LOT)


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


def _changed(session: ReplaySession, symbol: str, new: dict) -> str:
    """"stop to 1.08200, target removed"."""
    if "price" in new:                                   # its stop and target went along
        return f"moved to {price_text(session.data.symbols[symbol], new['price'])}"
    parts = []
    for name, value in new.items():
        if value is None:
            parts.append("trailing off" if name == "trail" else f"{name} removed")
        elif name == "units":
            parts.append(f"size to {size_text(value)}")
        elif name == "trail":
            parts.append(f"trailing by {pips_text(session, symbol, value)} pips")
        else:
            parts.append(f"{name} to {price_text(session.data.symbols[symbol], value)}")
    return ", ".join(parts)


def event_text(session: ReplaySession, event: Event) -> str:
    """One line for the list of what a rewind would undo."""
    item, symbol, new = "", "", event.new
    if event.trade is not None:
        t = session.engine.trade(event.trade)
        symbol, item = t.symbol, f"{symbol_name(t.symbol)} {t.side}"
    elif event.order is not None:
        o = next(e.new for e in session.engine.history(order=event.order) if e.kind is Kind.ORDER_PLACED)
        symbol, item = o["symbol"], f"{symbol_name(o['symbol'])} {o['side']} {o['type']} order"
    match event.kind:
        case Kind.TRADE_OPENED:
            what = f"opened, {size_text(new['units'])}" + (" (its order was filled)" if event.order else "")
        case Kind.TRADE_CLOSED:
            what = {"stop": "closed at its stop", "target": "closed at its target"}.get(new.get("reason"), "closed")
            if new["units"] < t.units:
                what += f", {size_text(new['units'])} of {size_text(t.units)}"
        case Kind.TRADE_CHANGED:
            item, what = item + ":", _changed(session, symbol, new)
        case Kind.ORDER_PLACED:
            what = "placed"
        case Kind.ORDER_CHANGED:
            item, what = item + ":", _changed(session, symbol, new)
        case Kind.ORDER_CANCELLED:
            what = "cancelled"
        case Kind.TAGS:
            what = "tags changed"
        case _:
            what = "note added"
    return f"{item} {what}".strip()
