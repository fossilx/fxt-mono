"""Orders, trades and balance, built only from events. Replaying the same events gives the same state."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, replace
from typing import Any

from .model import Close, EntryType, Event, Kind, Order, Reason, Side, Trade


def order_values(order: Order) -> dict[str, Any]:
    return {**asdict(order), "tags": list(order.tags)}


def trade_values(trade: Trade) -> dict[str, Any]:
    """A trade as it opens."""
    d = {**asdict(trade), "tags": list(trade.tags)}
    del d["closes"]
    return d


def _changes(values: dict[str, Any]) -> dict[str, Any]:
    return {k: tuple(v) if k == "tags" else v for k, v in values.items()}


class State:
    def __init__(self, balance: float, events: Iterable[Event] = ()):
        self.balance = balance
        self.orders: dict[int, Order] = {}          # pending
        self.trades: dict[int, Trade] = {}          # open and closed
        self.closed: list[int] = []                 # trade ids, in the order they were closed
        for event in events:
            self.apply(event)

    def open_trades(self, symbol: str | None = None) -> list[Trade]:
        return [t for t in self.trades.values() if t.is_open and symbol in (None, t.symbol)]

    def orders_on(self, symbol: str) -> list[Order]:
        return [o for o in self.orders.values() if o.symbol == symbol]

    def apply(self, e: Event) -> None:
        match e.kind:
            case Kind.ORDER_PLACED:
                v = _changes(e.new)
                self.orders[e.order] = Order(**{**v, "side": Side(v["side"]), "type": EntryType(v["type"])})
            case Kind.ORDER_CHANGED:
                self.orders[e.order] = replace(self.orders[e.order], **e.new)
            case Kind.ORDER_CANCELLED:
                del self.orders[e.order]
            case Kind.TRADE_OPENED:
                v = _changes(e.new)
                trade = Trade(**{**v, "side": Side(v["side"])})
                self.trades[e.trade] = trade
                self.balance -= trade.commission
                if e.order is not None:
                    del self.orders[e.order]
            case Kind.TRADE_CHANGED | Kind.TRADE_TRAILED:
                self.trades[e.trade] = replace(self.trades[e.trade], **e.new)
            case Kind.TRADE_CLOSED:
                v = dict(e.new)
                flagged = v.pop("ambiguous")
                close = Close(**{**v, "reason": Reason(v["reason"])})
                before = self.trades[e.trade]
                after = replace(before, closes=(*before.closes, close), ambiguous=before.ambiguous or flagged)
                self.trades[e.trade] = after
                self.balance += close.profit - close.commission
                if not after.is_open:
                    self.closed.append(e.trade)
            case Kind.TAGS:
                if e.trade is not None:
                    self.trades[e.trade] = replace(self.trades[e.trade], **_changes(e.new))
                else:
                    self.orders[e.order] = replace(self.orders[e.order], **_changes(e.new))
            case Kind.NOTE:
                pass
