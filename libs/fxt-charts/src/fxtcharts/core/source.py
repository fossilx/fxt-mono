"""Where a ReplayFeed gets its bars."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from .bars import Bars


@dataclass(frozen=True, slots=True)
class Instrument:
    symbol: str                       # as people write it, "EURUSD"
    description: str
    digits: int                       # decimals in a quoted price
    kind: str = "forex"
    source: str = ""                  # a short name, needed when a feed has several: "lake"
    source_name: str = ""             # what users read; empty: the short one
    resolution: int = 60              # seconds per bar of its data: 60 for 1-minute bars, 86400 for daily ones
    timezone: str = "America/New_York"
    hours: str = "24x7"               # when it trades, in that timezone, like "0930-1600"

    def __post_init__(self) -> None:
        if self.source and not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", self.source):
            raise ValueError(f"'{self.source}': a source's short name has small letters, digits and single dashes")

    @property
    def id(self) -> str:
        """What everything else calls it: "lake:EURUSD", or just "EURUSD" without a source."""
        return f"{self.source}:{self.symbol}" if self.source else self.symbol

    @property
    def pip(self) -> float:
        return 0.01 if self.digits <= 3 else 0.0001


class BarSource(Protocol):
    name: str

    def instruments(self) -> list[Instrument]:
        """The first one's bars set the clock: they tell when there is something to step to."""
        ...

    def bars(self, id: str) -> Bars:
        """An instrument's whole history at its resolution, sorted by time.

        A bar counts as known at its time plus the resolution, so a daily one is hidden for its whole day.
        Give daily bars 00:00 UTC of their date.
        """
        ...
