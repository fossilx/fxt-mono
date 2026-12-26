"""What one bar does to an order or a trade when there are no ticks to tell. Pure functions.

A bar gives four prices and not their order. Where that matters, the worse outcome for the trader is
assumed and the result is marked ambiguous.

To handle buys and sells alike, prices are multiplied by the side's sign: in these "signed" prices
higher is always better for an open trade, and dearer for an entry.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .model import EntryType, Order, PriceBar, Range, Reason, Side, Trade


class Entered(StrEnum):
    BEFORE = "before"                 # the trade was open when the bar began, or opened at its open
    LIMIT = "limit"                   # during the bar, as the price moved against the direction
    STOP = "stop"                     # during the bar, as the price moved with it


@dataclass(frozen=True, slots=True)
class Exit:
    price: float
    reason: Reason
    ambiguous: bool = False


def signed(r: Range, sign: int) -> Range:
    return r if sign > 0 else Range(-r.open, -r.low, -r.high, -r.close)


def exit_prices(bar: PriceBar, side: Side) -> Range:
    """Signed prices a trade can close at: bid for a buy, ask for a sell."""
    return signed(bar.bid if side is Side.BUY else bar.ask, side.sign)


def entry_prices(bar: PriceBar, side: Side) -> Range:
    """Signed prices an order can fill at: ask for a buy, bid for a sell."""
    return signed(bar.ask if side is Side.BUY else bar.bid, side.sign)


def entry_fill(order: Order, bar: PriceBar) -> tuple[float, Entered] | None:
    """The price an order fills at in this bar, and how; None when it isn't reached."""
    s = order.side.sign
    p, level = entry_prices(bar, order.side), order.price * s
    if order.type is EntryType.LIMIT:
        if p.open <= level:                                     # gapped past it: a better price
            return p.open * s, Entered.BEFORE
        return (order.price, Entered.LIMIT) if p.low <= level else None
    if p.open >= level:                                         # gapped past it: a worse price
        return p.open * s, Entered.BEFORE
    return (order.price, Entered.STOP) if p.high >= level else None


def touched(stop: float | None, target: float | None, side: Side, bar: PriceBar) -> tuple[bool, bool]:
    """Whether the bar reaches the stop, and the target."""
    s, p = side.sign, exit_prices(bar, side)
    return stop is not None and p.low <= stop * s, target is not None and p.high >= target * s


def past(trade: Trade, price: float) -> Exit | None:
    """The exit of a trade that could close at `price`, if that is at or past its stop or target."""
    s = trade.side.sign
    if trade.stop is not None and price * s <= trade.stop * s:
        return Exit(price, Reason.STOP)
    if trade.target is not None and price * s >= trade.target * s:
        return Exit(price, Reason.TARGET)
    return None


def exit_fill(trade: Trade, bar: PriceBar, entered: Entered = Entered.BEFORE) -> tuple[Exit | None, bool]:
    """How the bar closes the trade, if it does; and whether an exit it did not take was possible."""
    s, p = trade.side.sign, exit_prices(bar, trade.side)
    stop_hit, target_hit = touched(trade.stop, trade.target, trade.side, bar)
    # Already past a level at the first moment the trade could close: the market's price, not the level's.
    first = p.open if entered is Entered.BEFORE else trade.price * s - (bar.ask.open - bar.bid.open)
    if out := past(trade, first * s):
        return out, False
    trailed = trail_reaches(trade.trail, trade.stop, trade.side, bar)      # the stop may have moved first
    if stop_hit:
        # A stop entry comes on the way up, so the bar's low may be from before it.
        early = entered is Entered.STOP and p.close > trade.stop * s
        return Exit(trade.stop, Reason.STOP, ambiguous=target_hit or early or trailed), False
    if target_hit:
        # A limit entry comes on the way down, so the bar's high may be from before it.
        if entered is Entered.LIMIT and p.close < trade.target * s:
            return None, True
        return Exit(trade.target, Reason.TARGET, ambiguous=trailed), False
    return None, False


def trail_reaches(trail: float | None, stop: float | None, side: Side, bar: PriceBar) -> bool:
    """Whether a trailing stop that moves during the bar could also be hit in it."""
    if trail is None:
        return False
    p = exit_prices(bar, side)
    moved = p.high - trail
    return (stop is None or moved > stop * side.sign) and p.low <= moved + 1e-9    # moved is unrounded
