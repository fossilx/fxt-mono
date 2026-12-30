"""What a data source provides. Times are UTC seconds, as in fxt-charts; ticks are in milliseconds."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Literal, NamedTuple

import numpy as np
from pydantic import BaseModel, Field

from fxtcharts import Bars

from ..names import SLUG
from ..trading import Tick

Origin = Literal["local", "web"]
PriceSide = Literal["mid", "bid", "ask"]
PRICE_SIDE = Field("mid", title="Candle prices", description="Trades always fill at the bid and ask.",
                   json_schema_extra={"labels": {"mid": "Mid", "bid": "Bid (like MetaTrader)", "ask": "Ask"}})


class SourceError(Exception):
    """A source can't be opened or read. The message is for the user."""


class Cancelled(Exception):
    """The user stopped a download."""


@dataclass(frozen=True, slots=True)
class SymbolInfo:
    symbol: str
    description: str
    base: str = ""                    # EUR in EURUSD; empty for what isn't a currency pair
    quote: str = ""
    digits: int = 2
    years: tuple[int, ...] | None = None        # those with data; None: not known before asking for them
    resolution: int = 60              # seconds per bar: its lowest timeframe, and its smallest step in a trade
    tradable: bool = False            # only currency pairs can be, for now
    kind: str = "forex"
    timezone: str = "America/New_York"
    hours: str = "24x7"               # like "0930-1600", in that timezone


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

    def candles(self, side: PriceSide, volume: np.ndarray) -> Bars:
        """The bars to draw."""
        prices = [(b + a) / 2 for b, a in zip(self.bid, self.ask)] if side == "mid" else getattr(self, side)
        return Bars(self.time, *prices, volume)


@dataclass(frozen=True, slots=True)
class Wanted:
    """Prices a session is going to ask for."""

    symbol: str
    start: int
    end: int


# How far a download is (0 to 1), and what it is doing. Raises Cancelled when it should stop, so call it often.
type Report = Callable[[float, str], None]


class Source:
    """An opened source. Ranges include bars that open at `start` and exclude those that open at `end`.

    A bar counts as known at its time plus its symbol's resolution. Give daily bars 00:00 UTC of their date.
    """

    name: str
    downloads: ClassVar[bool] = False
    """True if prices have to be fetched first. A session then has only the symbols chosen for it."""

    def symbols(self) -> list[SymbolInfo]:
        raise NotImplementedError

    def prepare(self, wanted: Sequence[Wanted], report: Report) -> None:
        """Fetch what isn't there yet. Runs in the background, before a session opens; nothing is fetched later."""

    def candles(self, symbol: str, start: int, end: int) -> Bars:
        """What the charts draw."""
        raise NotImplementedError

    def quotes(self, symbol: str, start: int, end: int) -> QuoteBars:
        """What trades fill at. Has the same bars as `candles`. Only asked for tradable symbols."""
        raise NotImplementedError

    def ticks(self, symbol: str, start: int, end: int) -> Sequence[Tick] | None:
        """Ticks from `start` up to `end` (milliseconds), or None when there are none."""
        return None


class SourceConfig(BaseModel):
    """A source the user set up: a type with its settings."""

    id: str = Field(pattern=f"^{SLUG}$")
    name: str
    type: str
    params: dict[str, Any] = {}


class NoParams(BaseModel):
    pass


class SourceType:
    """A kind of source. `Params` becomes the form for setting one up."""

    id: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str] = ""
    origin: ClassVar[Origin | None] = None
    """Whether its prices are on this computer or come from the web. Shown behind the name; may be left out."""
    Params: ClassVar[type[BaseModel]] = NoParams

    def open(self, name: str, params: Any, cache: Path) -> Source:
        """`cache` is a folder of its own to keep downloads in, shared by every source of this type.

        Raises SourceError when it can't be used, so opening is also the test.
        """
        raise NotImplementedError
