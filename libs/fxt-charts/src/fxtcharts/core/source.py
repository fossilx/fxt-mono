"""Where a ReplayFeed gets its bars."""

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
    resolution: int                   # seconds per bar it holds: 60 for 1-minute bars, 3600 for hourly

    def instruments(self) -> list[Instrument]: ...

    def bars(self, symbol: str) -> Bars:
        """The symbol's whole history at that resolution, sorted by time."""
        ...
