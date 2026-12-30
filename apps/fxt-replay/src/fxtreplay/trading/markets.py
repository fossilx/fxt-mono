"""Markets: what one unit of something is, how its sizes and distances are written, and what a trade ties up.

Everything about a kind of thing to trade that differs from others belongs here. The engine and the screens
ask the instrument, which asks its market. To add one, make a subclass and put it in MARKETS.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .model import Instrument


class Market:
    """The rules most markets share: a price in `quote` for one unit of something that isn't money itself."""

    id: str
    name: str
    unit: str = "units"               # what sizes count, in the plural
    lot: int = 1                      # units in a lot, unless the instrument has its own

    def lot_of(self, i: Instrument) -> int:
        return self.lot

    def currencies(self, i: Instrument) -> tuple[str, ...]:
        """Those that must be converted to the account's: the money it is priced in."""
        return (i.quote,)

    def value(self, i: Instrument, units: int, price: float, to_account: Callable[[str], float]) -> float:
        """What so many units are worth in the account's currency; margin is this divided by the leverage."""
        return units * price * to_account(i.quote)

    # ---- distances, such as that of a stop, are typed and shown in steps of `step`, called `distance_name`

    def step(self, i: Instrument) -> float:
        """As a difference in price."""
        return 1.0

    def distance_name(self, i: Instrument) -> str:
        return i.quote

    def decimals(self, i: Instrument) -> int:
        return i.digits

    def least(self, i: Instrument) -> float:
        """A very small move, as a difference in price."""
        return 10 * 10 ** -i.digits


class Forex(Market):
    """Currency pairs. A unit is one of the first currency."""

    id = "forex"
    name = "Forex"
    lot = 100_000

    def currencies(self, i: Instrument) -> tuple[str, ...]:
        return (i.base, i.quote)

    def value(self, i: Instrument, units: int, price: float, to_account: Callable[[str], float]) -> float:
        return units * to_account(i.base)

    def step(self, i: Instrument) -> float:
        return 0.01 if i.digits <= 3 else 0.0001

    def distance_name(self, i: Instrument) -> str:
        return "pips"

    def decimals(self, i: Instrument) -> int:
        return 1

    def least(self, i: Instrument) -> float:
        return self.step(i)


class Metals(Market):
    """Gold and the like, per troy ounce. Distances are in money: some call 0.10 a pip of gold and others 0.01."""

    id = "metals"
    name = "Metals"
    unit = "oz"
    lots = {"XAU": 100, "XAG": 5_000, "XPT": 100, "XPD": 100}      # what most brokers use

    def lot_of(self, i: Instrument) -> int:
        return self.lots.get(i.base, 100)


FOREX, METALS = Forex(), Metals()
MARKETS: dict[str, Market] = {m.id: m for m in (FOREX, METALS)}


def market_of(base: str) -> str:
    """The id of the market for what is priced in a currency: a metal by its code, or another currency."""
    return METALS.id if base in METALS.lots else FOREX.id
