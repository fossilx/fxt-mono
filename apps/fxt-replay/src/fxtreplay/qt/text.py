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


def event_text(session: ReplaySession, event: Event) -> str:
    """One line for the list of what a rewind would undo."""
    item, new = "", event.new
    if event.trade is not None:
        t = session.engine.trade(event.trade)
        item = f"{t.symbol} {t.side}"
    elif event.order is not None:
        symbol = next((e.new["symbol"] for e in session.engine.history(order=event.order) if "symbol" in e.new), "")
        item = f"{symbol} order"
    match event.kind:
        case Kind.TRADE_OPENED:
            what = f"opened, {size_text(new['units'])}"
        case Kind.TRADE_CLOSED:
            what = {"stop": "closed at its stop", "target": "closed at its target"}.get(new.get("reason"), "closed")
        case Kind.TRADE_CHANGED:
            what = " and ".join(new) + " changed"
        case Kind.ORDER_PLACED:
            what = "placed"
        case Kind.ORDER_CHANGED:
            what = "changed"
        case Kind.ORDER_CANCELLED:
            what = "cancelled"
        case Kind.TAGS:
            what = "tags changed"
        case _:
            what = "note added"
    return f"{item} {what}".strip()
