"""The account: currency conversion, margin, sizes and statistics."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .model import Instrument, Quote, Side, Trade, TradingError


@dataclass(frozen=True, slots=True)
class AccountSpec:
    """Fixed when the session is created."""

    balance: float = 10_000.0
    currency: str = "USD"
    commission_per_lot: float = 0.0                 # account currency, paid when opening and again when closing
    leverage: float = 50.0                          # only used to show margin; nothing enforces it yet
    # for sources without the pair: value of 1 unit of a currency in the account's currency
    fixed_rates: Mapping[str, float] = field(default_factory=dict)

    def commission(self, instrument: Instrument, units: int) -> float:
        return self.commission_per_lot * units / instrument.lot_size


def _converts(i: Instrument) -> bool:
    """Whether its price turns one currency into another."""
    return {i.base, i.quote} == set(i.currencies)


class Rates:
    """Converts money to the account's currency at the current mid prices."""

    def __init__(self, spec: AccountSpec, instruments: Mapping[str, Instrument], quotes: Mapping[str, Quote]):
        self.spec = spec
        self.quotes = quotes
        self._pairs: dict[tuple[str, str], str] = {}
        for i in instruments.values():
            self.add(i)

    def add(self, instrument: Instrument) -> None:
        if _converts(instrument):
            self._pairs[instrument.base, instrument.quote] = instrument.symbol

    def _direct(self, a: str, b: str) -> float | None:
        if a == b:
            return 1.0
        if q := self.quotes.get(self._pairs.get((a, b), "")):
            return q.mid
        if q := self.quotes.get(self._pairs.get((b, a), "")):
            return 1 / q.mid
        return None

    def to_account(self, currency: str) -> float:
        """What one unit of `currency` is worth."""
        home = self.spec.currency
        if (rate := self._direct(currency, home)) is not None:
            return rate
        for via in ("USD", "EUR"):
            a, b = self._direct(currency, via), self._direct(via, home)
            if a is not None and b is not None:
                return a * b
        if currency in self.spec.fixed_rates:
            return self.spec.fixed_rates[currency]
        raise TradingError(f"No {currency}/{home} price to convert with. Give the account a fixed rate for {currency}.")


def conversion_symbols(instruments: Iterable[Instrument], currency: str, home: str) -> list[str] | None:
    """The pairs needed to turn `currency` into `home`, the way Rates does it; None if there is no way."""
    pairs = {frozenset((i.base, i.quote)): i.symbol for i in instruments if _converts(i)}

    def direct(a: str, b: str) -> list[str] | None:
        if a == b:
            return []
        symbol = pairs.get(frozenset((a, b)))
        return None if symbol is None else [symbol]

    if (found := direct(currency, home)) is not None:
        return found
    for via in ("USD", "EUR"):
        a, b = direct(currency, via), direct(via, home)
        if a is not None and b is not None:
            return a + b
    return None


def missing_rates(instruments: Iterable[Instrument], home: str) -> list[str]:
    """Currencies that can't be converted to `home`: trading them needs a fixed rate."""
    every = list(instruments)
    return sorted({c for i in every for c in i.currencies if conversion_symbols(every, c, home) is None})


def profit(trade_side: Side, entry: float, price: float, units: int, rate: float) -> float:
    return (price - entry) * trade_side.sign * units * rate


def units_for_risk(money: float, entry: float, stop: float, rate: float) -> int:
    """The size that loses `money` (account currency) between `entry` and `stop`. Commission isn't counted."""
    distance = abs(entry - stop)
    if distance <= 0:
        raise TradingError("A size in % risk needs a stop away from the entry price.")
    return math.floor(money / (distance * rate) + 1e-6)


# ---------------------------------------------------------------------- statistics


@dataclass(frozen=True, slots=True)
class OpenStats:
    """The account right now."""

    trades: int
    balance: float
    profit: float                     # of open trades, if closed at the current prices
    realized: float                   # already booked by open trades: partial closes less commission
    used_margin: float
    risk: float                       # lost from here if every stop were hit at its price
    without_stop: int                 # trades `risk` says nothing about

    @property
    def equity(self) -> float:
        return self.balance + self.profit

    @property
    def free_margin(self) -> float:
        return self.equity - self.used_margin

    @property
    def margin_level(self) -> float | None:
        """Equity in % of the used margin."""
        return 100 * self.equity / self.used_margin if self.used_margin else None


@dataclass(frozen=True, slots=True)
class ClosedStats:
    """Completely closed trades. Profits include commission."""

    trades: int = 0
    wins: int = 0
    losses: int = 0
    profit: float = 0.0
    commission: float = 0.0
    average_win: float | None = None
    average_loss: float | None = None                # negative
    profit_factor: float | None = None               # None without losses
    largest_drawdown: float = 0.0                    # deepest fall from a high, trade by trade
    ambiguous: int = 0

    @property
    def win_rate(self) -> float | None:
        return self.wins / self.trades if self.trades else None

    @property
    def expectancy(self) -> float | None:
        """Average result per trade."""
        return self.profit / self.trades if self.trades else None


def r_multiple(trade: Trade, first_stop: float | None) -> float | None:
    """The result as a multiple of what was risked at first, by price, so without commission. None without a stop."""
    risked = 0.0 if first_stop is None else (trade.price - first_stop) * trade.side.sign * trade.units
    if risked <= 0:
        return None
    return sum((c.price - trade.price) * trade.side.sign * c.units for c in trade.closes) / risked


def closed_stats(trades: Iterable[Trade]) -> ClosedStats:
    """`trades` in the order they were closed; open ones are left out."""
    done = [t for t in trades if not t.is_open]
    results = [t.realized for t in done]
    wins, losses = [r for r in results if r > 0], [r for r in results if r < 0]
    total = high = fall = 0.0
    for r in results:
        total += r
        high = max(high, total)
        fall = max(fall, high - total)
    return ClosedStats(
        trades=len(done), wins=len(wins), losses=len(losses), profit=sum(results),
        commission=sum(t.commission + sum(c.commission for c in t.closes) for t in done),
        average_win=sum(wins) / len(wins) if wins else None,
        average_loss=sum(losses) / len(losses) if losses else None,
        profit_factor=sum(wins) / -sum(losses) if losses else None,
        largest_drawdown=fall, ambiguous=sum(t.ambiguous for t in done),
    )
