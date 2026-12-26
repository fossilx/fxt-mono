"""Made-up prices, for trying things out: the ones the fxt-charts demo uses, with a fixed spread."""

from __future__ import annotations

from datetime import timedelta

import numpy as np
from pydantic import BaseModel, Field

from fxtcharts import Bars
from fxtcharts.demo.synthetic import END, START, SyntheticSource

from .base import PRICE_SIDE, PriceSide, QuoteBars, Source, SourceType, SymbolInfo


class SyntheticParams(BaseModel):
    spread: float = Field(1.0, title="Spread", ge=0, le=50, description="The same all day.",
                          json_schema_extra={"unit": "pips", "step": 0.1, "decimals": 1})
    price: PriceSide = PRICE_SIDE


class Synthetic(Source):
    resolution = 60

    def __init__(self, name: str, params: SyntheticParams):
        self.name = name
        self._params = params
        self._data = SyntheticSource()
        self._pips = {i.symbol: i.pip for i in self._data.instruments()}

    def symbols(self) -> list[SymbolInfo]:
        years = tuple(range(START.year, (END - timedelta(days=1)).year + 1))
        return [SymbolInfo(i.symbol, i.description, i.symbol[:3], i.symbol[3:], i.digits, years)
                for i in self._data.instruments()]

    def _middle(self, symbol: str, start: int, end: int) -> Bars:
        bars = self._data.bars(symbol)
        return bars[slice(*np.searchsorted(bars.time, (start, end)))]

    def candles(self, symbol: str, start: int, end: int) -> Bars:
        b = self._middle(symbol, start, end)
        if self._params.price == "mid":
            return b
        side = getattr(self.quotes(symbol, start, end), self._params.price)
        return Bars(b.time, *side, b.volume)

    def quotes(self, symbol: str, start: int, end: int) -> QuoteBars:
        return QuoteBars.around(self._middle(symbol, start, end), self._params.spread * self._pips[symbol])


class SyntheticType(SourceType):
    id = "synthetic"
    name = "Made-up prices"
    description = "Two years of invented forex prices. The same ones every time."
    Params = SyntheticParams

    def open(self, name: str, params: SyntheticParams) -> Source:
        return Synthetic(name, params)
