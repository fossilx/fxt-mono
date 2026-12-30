"""Prices downloaded from Dukascopy: currency pairs and metals to trade, and indices, stocks and more for reference.

It needs `dukascopy-python`, and shows what a download plugin takes: symbols() and fetch().
"""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import dukascopy_python as dukascopy
import numpy as np
import requests
from dukascopy_python import OfferSide, TimeUnit
from dukascopy_python.instruments import INSTRUMENT_CODE_TO_DATA
from pydantic import BaseModel, Field

from ..plugins import Plugin
from ..trading import METALS, market_of
from .base import PRICE_SIDE, Prices, PriceSide, QuoteBars, SourceError, SourceType, SymbolInfo
from .download import DownloadSource

INTERVALS = {"1MIN": (60, 1, TimeUnit.MINUTE), "5MIN": (300, 5, TimeUnit.MINUTE), "15MIN": (900, 15, TimeUnit.MINUTE),
             "1HOUR": (3600, 1, TimeUnit.HOUR), "1DAY": (86_400, 1, TimeUnit.DAY)}
KINDS = {"FX_MAJOR": "forex", "FX_CROSS": "forex", "FX_RSRV": "forex", "FX_METAL": "commodity", "COM_SPOT": "commodity",
         "IDX_CASH": "index", "STK_CASH": "stock", "ETF": "fund", "CRYPTO_CURR": "crypto", "BONDS": "bond"}
logging.getLogger("dukascopy").setLevel(logging.WARNING)            # it prints every request


class DukascopyParams(BaseModel):
    interval: Literal["1MIN", "5MIN", "15MIN", "1HOUR", "1DAY"] = Field(
        "1HOUR", title="Bars", description="The lowest timeframe. Smaller ones take longer to download.",
        json_schema_extra={"labels": {"1MIN": "1 minute", "5MIN": "5 minutes", "15MIN": "15 minutes",
                                      "1HOUR": "1 hour", "1DAY": "1 day"}})
    price: PriceSide = PRICE_SIDE


def _symbol(code: str) -> SymbolInfo | None:
    d = INSTRUMENT_CODE_TO_DATA[code]
    kind = KINDS.get(d["platformGroupId"])
    if kind is None:
        return None
    base, _, quote = d["name"].rpartition("/")
    base = base.removesuffix(".CMD")
    pair = kind == "forex"
    tradable = pair or base in METALS.lots and quote not in METALS.lots
    return SymbolInfo(base + quote if pair else d["name"], d["description"] or d["name"], base if tradable else "",
                      quote if tradable else "", d["priceScale"] or 2, tradable=tradable, kind=kind,
                      market=market_of(base))


class DukascopySource(DownloadSource):
    def __init__(self, name: str, params: DukascopyParams, cache: Path):
        resolution, self._count, self._unit = INTERVALS[params.interval]
        super().__init__(name, cache / params.interval, resolution, params.price)
        self._codes = {s.symbol: code for code in INSTRUMENT_CODE_TO_DATA if (s := _symbol(code))}

    def symbols(self) -> list[SymbolInfo]:
        found = [replace(_symbol(code), resolution=self.resolution) for code in self._codes.values()]
        order = list(dict.fromkeys(KINDS.values()))
        return sorted(found, key=lambda s: (order.index(s.kind), s.symbol))

    def fetch(self, symbol: str, start: int, end: int) -> tuple[QuoteBars, np.ndarray]:
        if symbol not in self._codes:
            raise SourceError(f"Dukascopy has no {symbol}.")
        bid, ask = (self._side(symbol, side, start, end) for side in (OfferSide.BID, OfferSide.ASK))
        time, i, j = np.intersect1d(bid[0], ask[0], return_indices=True)            # sorted, without repeats
        traded = bid[5][i] > 0                                                      # closed hours come as flat bars
        time, i, j = time[traded], i[traded], j[traded]
        return (QuoteBars(time.astype(np.int64), Prices(*bid[1:5, i]), Prices(*ask[1:5, j])), bid[5][i])

    def _side(self, symbol: str, side: OfferSide, start: int, end: int) -> np.ndarray:
        """Rows: time, open, high, low, close, volume."""
        found = dukascopy.fetch_candles(self._codes[symbol], self._count, self._unit, side,
                                        datetime.fromtimestamp(start, UTC), datetime.fromtimestamp(end, UTC),
                                        create_session=_Session)
        rows = [(c.timestamp.timestamp(), c.open, c.high, c.low, c.close, c.volume) for c in found]
        return np.array(rows, dtype=np.float64).reshape(-1, 6).T


class _Session(requests.Session):
    """The library's own has no timeout, so a lost connection would hang it."""

    def __init__(self) -> None:
        super().__init__()
        for prefix, adapter in dukascopy.create_session(retries=3).adapters.items():
            self.mount(prefix, adapter)

    def request(self, *args, **kwargs):
        response = super().request(*args, **{"timeout": 30, **kwargs})
        response.raise_for_status()
        return response


class DukascopyType(SourceType):
    id = "dukascopy"
    name = "dukascopy-python"
    origin = "web"
    description = "Downloads currency pairs, indices, metals, energy, stocks and more, for free, and keeps them."
    Params = DukascopyParams

    def open(self, name: str, params: DukascopyParams, cache: Path) -> DukascopySource:
        return DukascopySource(name, params, cache)


class DukascopyPlugin(Plugin):
    id = "dukascopy"
    name = "dukascopy-python"

    def source_types(self) -> list[SourceType]:
        return [DukascopyType()]


plugin = DukascopyPlugin()
