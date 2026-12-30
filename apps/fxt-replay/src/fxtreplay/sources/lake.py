"""The fxt data lake: bars from its derived layer, ticks from its raw layer. Read-only."""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import BaseModel, Field

from fxtcharts import Bars
from fxtlake.derived.bars import get_interval
from fxtlake.paths import Lake
from fxtlake.schemas import BAR_OHLC, BAR_TIME, TICK_TIME
from fxtlake.settings import ENV_VAR, LakeSettings

from ..plugins import Plugin
from ..trading import METALS, Tick, market_of
from .base import PRICE_SIDE, Prices, PriceSide, QuoteBars, Source, SourceError, SourceType, SymbolInfo


class LakeParams(BaseModel):
    root: str = Field("", title="Lake folder", json_schema_extra={"browse": "folder"},
                      description=f"The folder with raw/ and derived/. Empty: the one {ENV_VAR} points to.")
    interval: Literal["1MIN", "5MIN", "15MIN", "30MIN", "1HOUR"] = Field(
        "1MIN", title="Bars", description="The smallest step and the lowest timeframe.",
        json_schema_extra={"labels": {"1MIN": "1 minute", "5MIN": "5 minutes", "15MIN": "15 minutes",
                                      "30MIN": "30 minutes", "1HOUR": "1 hour"}})
    price: PriceSide = PRICE_SIDE
    use_ticks: bool = Field(True, title="Use ticks", description="Read ticks where the bars can't tell what happened first.")
    source: str = Field("dukascopy", title="Data from")
    market: str = Field("forex", title="Market")


def default_lake() -> Path | None:
    return LakeSettings().lake if os.environ.get(ENV_VAR) else None


class LakeSource(Source):
    def __init__(self, name: str, params: LakeParams):
        self.name = name
        self._params = params
        root = params.root.strip()
        folder = Path(root).expanduser() if root else default_lake()
        if folder is None:
            raise SourceError(f"Choose the lake's folder, or set {ENV_VAR}.")
        if not (folder / "derived").is_dir():
            raise SourceError(f"{folder} isn't an fxt lake: it has no derived folder.")
        lake = Lake(root=folder.resolve())
        keys = {"source": params.source, "market": params.market}
        self._bars = self._files(lake.derived.scan(**keys, interval=params.interval))
        if not self._bars:
            raise SourceError(f"The lake has no {params.interval} bars from {params.source} for {params.market}.")
        self._ticks = {}
        if params.use_ticks and (folder / "raw").is_dir():
            self._ticks = self._files(lake.raw.scan(**keys, interval="TICK"))

    @staticmethod
    def _files(found: list) -> dict[str, dict[int, Path]]:
        """{symbol: {year: file}} of the currency pairs."""
        out: dict[str, dict[int, Path]] = {}
        for key, path in found:
            if len(key.symbol) == 6 and key.symbol.isalpha():
                out.setdefault(key.symbol, {})[key.year] = path
        return out

    def symbols(self) -> list[SymbolInfo]:
        return [SymbolInfo(s, f"{s[:3]} / {s[3:]}", s[:3], s[3:], 3 if s.endswith("JPY") or s[:3] in METALS.lots else 5, tuple(sorted(years)),
                           get_interval(self._params.interval).seconds, tradable=True, market=market_of(s[:3]))
                for s, years in sorted(self._bars.items())]

    def _read(self, symbol: str, start: int, end: int, columns: list[str]) -> pl.DataFrame:
        if symbol not in self._bars:
            raise SourceError(f"The lake has no {symbol}.")
        first, last = _when(start * 1000), _when(end * 1000)
        files = [f for y, f in sorted(self._bars[symbol].items()) if first.year <= y <= last.year]
        time = pl.col(BAR_TIME)
        if not files:
            return pl.DataFrame(schema={BAR_TIME: pl.Int64, **dict.fromkeys(columns, pl.Float64)})
        try:
            return (pl.concat([pl.scan_parquet(f, hive_partitioning=False).select(BAR_TIME, *columns) for f in files])
                    .filter(time >= first, time < last).sort(BAR_TIME)
                    .with_columns(time.dt.epoch("s"), *(pl.col(c).cast(pl.Float64) for c in columns)).collect())
        except (pl.exceptions.PolarsError, OSError) as exc:
            raise SourceError(f"The lake's {symbol} bars can't be read: {str(exc).splitlines()[0]}") from exc

    def candles(self, symbol: str, start: int, end: int) -> Bars:
        d = self._read(symbol, start, end, [*(f"{self._params.price}_{x}" for x in BAR_OHLC), "tick_count"])
        return Bars(*(d[c].to_numpy() for c in d.columns))

    def quotes(self, symbol: str, start: int, end: int) -> QuoteBars:
        d = self._read(symbol, start, end, [f"{side}_{x}" for side in ("bid", "ask") for x in BAR_OHLC])
        time, *prices = (d[c].to_numpy() for c in d.columns)
        return QuoteBars(time, Prices(*prices[:4]), Prices(*prices[4:]))

    def ticks(self, symbol: str, start: int, end: int) -> Sequence[Tick] | None:
        first, last = _when(start), _when(end)
        file = self._ticks.get(symbol, {}).get(first.year)
        if file is None:
            return None
        time = pl.col(TICK_TIME)
        try:
            d = (pl.scan_parquet(file, hive_partitioning=False).filter(time >= first, time < last)
                 .select(time.dt.epoch("ms"), "bidPrice", "askPrice").collect())
        except (pl.exceptions.PolarsError, OSError) as exc:
            raise SourceError(f"The lake's {symbol} ticks can't be read: {str(exc).splitlines()[0]}") from exc
        return [Tick(*row) for row in d.iter_rows()] or None


def _when(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, UTC)


class LakeType(SourceType):
    id = "fxt-lake"
    name = "fxt:lake"
    origin = "local"
    description = "Your own history, with real spreads and, where the lake has them, ticks."
    Params = LakeParams

    def open(self, name: str, params: LakeParams, cache: Path) -> Source:
        return LakeSource(name, params)


class LakePlugin(Plugin):
    id = "fxt-lake"
    name = "fxt:lake"

    def source_types(self) -> list[SourceType]:
        return [LakeType()]


plugin = LakePlugin()
