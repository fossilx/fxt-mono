"""Where 1-minute bars come from. The rest of the app only knows this protocol."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .bars import Bars


@dataclass(frozen=True, slots=True)
class Instrument:
    symbol: str
    description: str
    digits: int                       # decimals in a quoted price
    kind: str = "forex"

    @property
    def pip(self) -> float:
        return 0.01 if self.digits <= 3 else 0.0001


class BarSource(Protocol):
    name: str

    def instruments(self) -> list[Instrument]: ...

    def minutes(self, symbol: str) -> Bars:
        """The symbol's whole 1-minute history, sorted by time."""
        ...
