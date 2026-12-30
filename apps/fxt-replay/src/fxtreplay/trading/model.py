"""What the trade engine works with. Times are UTC milliseconds; sizes are units of the base (euros, ounces)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

from .markets import FOREX, Market


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"

    @property
    def sign(self) -> int:
        return 1 if self is Side.BUY else -1


class EntryType(StrEnum):
    LIMIT = "limit"
    STOP = "stop"


class Reason(StrEnum):
    """Why (part of) a trade was closed."""

    USER = "user"
    STOP = "stop"
    TARGET = "target"


class TradingError(ValueError):
    """A request the engine refuses. The message is for the user."""


# ---------------------------------------------------------------------- market


@dataclass(frozen=True, slots=True)
class Instrument:
    symbol: str                       # its id, unique in the engine; it may name the source too, "lake:EURUSD"
    base: str                         # what is bought: EUR in EURUSD
    quote: str                        # the currency of its price: USD in EURUSD
    digits: int = 5                   # decimals in a price
    leverage: float | None = None     # None: the account's
    market: Market = FOREX
    lot: int | None = None            # units in a lot; None: the market's

    @property
    def name(self) -> str:
        return self.symbol.rpartition(":")[2]

    @property
    def pip(self) -> float:
        """The step that distances are counted in; not every market calls it a pip."""
        return self.market.step(self)

    @property
    def distance_name(self) -> str:
        return self.market.distance_name(self)

    @property
    def lot_size(self) -> int:
        return self.lot or self.market.lot_of(self)

    @property
    def currencies(self) -> tuple[str, ...]:
        return self.market.currencies(self)


@dataclass(frozen=True, slots=True)
class Quote:
    bid: float
    ask: float

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    def to_open(self, side: Side) -> float:
        return self.ask if side is Side.BUY else self.bid

    def to_close(self, side: Side) -> float:
        return self.bid if side is Side.BUY else self.ask


@dataclass(frozen=True, slots=True)
class Range:
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True, slots=True)
class PriceBar:
    """A finished base bar. `end` is when it became known: the clock after it."""

    symbol: str
    start: int
    end: int
    bid: Range
    ask: Range


@dataclass(frozen=True, slots=True)
class Tick:
    time: int
    bid: float
    ask: float


# (symbol, start, end) -> the ticks in that time, or None when there are none
TickLoader = Callable[[str, int, int], Sequence[Tick] | None]


# ---------------------------------------------------------------------- orders and trades


@dataclass(frozen=True, slots=True)
class Order:
    """A pending entry."""

    id: int
    symbol: str
    side: Side
    type: EntryType
    units: int
    price: float
    stop: float | None = None
    target: float | None = None
    trail: float | None = None        # distance in price; the stop follows the market this far behind
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Close:
    at: int                           # market time: the tick, or the start of the bar it happened in
    units: int
    price: float
    reason: Reason
    profit: float                     # account currency, before commission
    commission: float


@dataclass(frozen=True, slots=True)
class Trade:
    id: int
    symbol: str
    side: Side
    units: int                        # as opened
    price: float
    at: int                           # market time of the entry
    stop: float | None = None
    target: float | None = None
    trail: float | None = None
    commission: float = 0.0           # paid to open
    closes: tuple[Close, ...] = ()
    ambiguous: bool = False           # a bar left open what really happened (see fills.py)
    order: int | None = None          # the pending order it came from
    tags: tuple[str, ...] = ()

    @property
    def open_units(self) -> int:
        return self.units - sum(c.units for c in self.closes)

    @property
    def is_open(self) -> bool:
        return self.open_units > 0

    @property
    def realized(self) -> float:
        """Profit of the closed part, less all commission so far."""
        return sum(c.profit - c.commission for c in self.closes) - self.commission


# ---------------------------------------------------------------------- history


class Kind(StrEnum):
    ORDER_PLACED = "order_placed"
    ORDER_CHANGED = "order_changed"
    ORDER_CANCELLED = "order_cancelled"
    TRADE_OPENED = "trade_opened"
    TRADE_CHANGED = "trade_changed"
    TRADE_TRAILED = "trade_trailed"   # the trailing stop moved by itself
    TRADE_CLOSED = "trade_closed"     # all or part of it
    TAGS = "tags"
    NOTE = "note"


@dataclass(frozen=True, slots=True)
class Event:
    """One line of history. The engine's whole state follows from its events.

    `time` is when the session's clock knew about it, which decides what a rewind undoes.
    `new` and `old` hold plain values, so events can be stored as JSON.
    """

    seq: int
    time: int
    kind: Kind
    order: int | None = None
    trade: int | None = None
    new: dict[str, Any] = field(default_factory=dict)
    old: dict[str, Any] = field(default_factory=dict)
    note: str = ""

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_json(d: dict[str, Any]) -> Event:
        return Event(**{**d, "kind": Kind(d["kind"])})
