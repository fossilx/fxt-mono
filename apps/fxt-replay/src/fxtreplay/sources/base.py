"""What a data source provides. Times are UTC seconds, as in fxt-charts; ticks are in milliseconds."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, ClassVar, Literal, NamedTuple

import numpy as np
from pydantic import BaseModel, Field

from fxtcharts import Bars

from ..trading import Tick

PriceSide = Literal["mid", "bid", "ask"]
PRICE_SIDE = Field("mid", title="Candle prices", description="Trades always fill at the bid and ask.",
                   json_schema_extra={"labels": {"mid": "Mid", "bid": "Bid (like MetaTrader)", "ask": "Ask"}})


class SourceError(Exception):
    """A source can't be opened or read. The message is for the user."""


@dataclass(frozen=True, slots=True)
class SymbolInfo:
    symbol: str
    description: str
    base: str
    quote: str
    digits: int
    years: tuple[int, ...]            # those with data


class Prices(NamedTuple):
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray


@dataclass(frozen=True, slots=True)
class QuoteBars:
    """Bid and ask bars, sorted by `time` (the bar's open)."""

    time: np.ndarray
    bid: Prices
    ask: Prices

    def __len__(self) -> int:
        return len(self.time)

    @staticmethod
    def around(bars: Bars, spread: float) -> QuoteBars:
        """For a source that has one price only."""
        middle = Prices(bars.open, bars.high, bars.low, bars.close)
        return QuoteBars(bars.time, Prices(*(p - spread / 2 for p in middle)), Prices(*(p + spread / 2 for p in middle)))


class Source:
    """An opened source. Ranges include bars that open at `start` and exclude those that open at `end`."""

    name: str
    resolution: int                   # seconds per bar; nothing finer can be shown or stepped

    def symbols(self) -> list[SymbolInfo]:
        raise NotImplementedError

    def candles(self, symbol: str, start: int, end: int) -> Bars:
        """What the charts draw."""
        raise NotImplementedError

    def quotes(self, symbol: str, start: int, end: int) -> QuoteBars:
        """What trades fill at. Has the same bars as `candles`."""
        raise NotImplementedError

    def ticks(self, symbol: str, start: int, end: int) -> Sequence[Tick] | None:
        """Ticks from `start` up to `end` (milliseconds), or None when there are none."""
        return None


class SourceConfig(BaseModel):
    """A source the user set up: a type with its settings."""

    id: str
    name: str
    type: str
    params: dict[str, Any] = {}


class SourceType:
    """A kind of source. `Params` becomes the form for setting one up."""

    id: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str] = ""
    Params: ClassVar[type[BaseModel]]

    def open(self, name: str, params: Any) -> Source:
        """Raises SourceError when it can't be used, so opening is also the test."""
        raise NotImplementedError
