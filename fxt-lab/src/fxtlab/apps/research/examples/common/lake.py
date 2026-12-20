#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `examples`: lake selection helpers

Shared by the example projects that read the lake (p01_query, p02_cusum, ...).
Choices come from the files actually in the lake, so a picker only ever offers
values that exist (same idea as the ingest consolidator's choices, but read
from the lake instead of the downloads folder).

    lake = get_lake()
    choices(lake, "symbol", source="dukascopy", market="forex")      ["EURJPY", ...]
    sel  = LakeSelection(layer="derived", source="dukascopy", market="forex",
                         symbols=("EURJPY",), interval="1HOUR", years=(2023, 2024))
    lf   = sel.scan(lake)                                             pl.LazyFrame
    summary(lf)                                                       rows/time range per symbol-year
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from fxtlake.paths import Lake, LakeKey, LakeType

__all__ = [
    "LEVELS", "TIME_COLS",
    "lake_keys", "choices", "layers_for",
    "LakeSelection", "time_col", "summary", "describe_columns",
]

#: selection levels, in lake directory order: source, market, symbol, interval, year
LEVELS: tuple[str, ...] = LakeKey.partitions()

#: bar files use `time` (bar open); raw tick files use `dtime`
TIME_COLS: tuple[str, ...] = ("time", "dtime")


#!================================================================================(80)
#! what's in the lake
#!--------------------------------------------------------------------------------(80)
def _is_many(v: Any) -> bool:
    return isinstance(v, (list, tuple, set, frozenset))


def lake_keys(lake: Lake, layer: LakeType | str | None = None, **selected: Any) -> list[tuple[str, LakeKey]]:
    """ (layer, key) for every lake file matching `selected`.

        `selected` values may be a single value or a list (any of); None means
        any. `layer=None` looks in both raw/ and derived/.
    """
    if bad := set(selected) - set(LEVELS):
        raise ValueError(f"unknown level(s): {sorted(bad)}; expected {LEVELS}")
    single = {k: v for k, v in selected.items() if v is not None and not _is_many(v)}
    many = {k: {str(x) for x in v} for k, v in selected.items() if _is_many(v)}

    layers = [LakeType(layer)] if layer is not None else [LakeType.RAW, LakeType.DERIVED]
    out: list[tuple[str, LakeKey]] = []
    for lt in layers:
        for key, _path in lake.layer(lt).scan(**single):
            if all(str(getattr(key, k)) in vals for k, vals in many.items()):
                out.append((str(lt), key))
    return out


def choices(lake: Lake, level: str, layer: LakeType | str | None = None, **selected: Any) -> list:
    """ Values of `level` present in the lake for the levels already selected. """
    if level not in LEVELS:
        raise ValueError(f"unknown level {level!r}; expected {LEVELS}")
    return sorted({getattr(key, level) for _lt, key in lake_keys(lake, layer, **selected)})


def layers_for(lake: Lake, **selected: Any) -> list[str]:
    """ Layers (raw / derived) holding files for this selection, derived first. """
    found = {lt for lt, _key in lake_keys(lake, None, **selected)}
    return [str(lt) for lt in (LakeType.DERIVED, LakeType.RAW) if str(lt) in found]


#!================================================================================(80)
#! a selection
#!--------------------------------------------------------------------------------(80)
@dataclass(frozen=True)
class LakeSelection:
    """ One fully specified selection: a layer, one source/market/interval,
        one or more symbols and years. """
    layer: str
    source: str
    market: str
    symbols: tuple[str, ...]
    interval: str
    years: tuple[int, ...]

    def filters(self) -> dict[str, Any]:
        return dict(source=self.source, market=self.market, symbol=list(self.symbols),
                    interval=self.interval, year=list(self.years))

    def files(self, lake: Lake) -> list[Path]:
        keys = [k for _lt, k in lake_keys(lake, self.layer, **self.filters())]
        return [lake.layer(self.layer).file(k) for k in keys]

    def scan(self, lake: Lake, *, keys: bool = True, limit: int = 0) -> pl.LazyFrame:
        """ Lazy frame over the selection, symbol by symbol then year by year
            (so rows are in time order within a symbol). `limit=0` = no limit.
            `keys=True` adds the partition columns (source ... year). """
        frames = [
            lake.scan_lf(self.layer, keys=keys, source=self.source, market=self.market,
                         symbol=sym, interval=self.interval, year=year)
            for sym in self.symbols
            for year in self.years
            if lake_keys(lake, self.layer, source=self.source, market=self.market,
                         symbol=sym, interval=self.interval, year=year)
        ]
        if not frames:
            raise FileNotFoundError(f"no lake files for {self}")
        lf = pl.concat(frames, how="vertical")
        return lf.head(limit) if limit else lf

    def label(self) -> str:
        yrs = f"{self.years[0]}" if len(self.years) == 1 else f"{self.years[0]}-{self.years[-1]}"
        return f"{self.layer}: {self.source}/{self.market}/{','.join(self.symbols)}/{self.interval}/{yrs}"


#!================================================================================(80)
#! summaries
#!--------------------------------------------------------------------------------(80)
def time_col(columns: Iterable[str]) -> str | None:
    """ The time column of a lake frame (`time` for bars, `dtime` for ticks). """
    cols = set(columns)
    return next((c for c in TIME_COLS if c in cols), None)


def summary(lf: pl.LazyFrame) -> pl.DataFrame:
    """ Rows and time range per symbol/year (reads only the time column).
        Expects the partition columns (`scan(keys=True)`). """
    tcol = time_col(lf.collect_schema().names())
    aggs = [pl.len().alias("rows")]
    if tcol:
        aggs += [pl.col(tcol).min().alias("first"), pl.col(tcol).max().alias("last")]
    return lf.group_by("symbol", "year").agg(aggs).sort("symbol", "year").collect()


def describe_columns(df: pl.DataFrame) -> pl.DataFrame:
    """ `describe()` of the numeric columns, one row per column (count, null_count,
        mean, std, min, 25%, 50%, 75%, max): readable for wide bar/tick schemas. """
    numeric = [c for c, dt in df.schema.items() if dt.is_numeric() and c != "year"]
    if not numeric or df.is_empty():
        return pl.DataFrame({"column": numeric})
    d = df.select(numeric).describe()
    return d.transpose(include_header=True, header_name="column", column_names="statistic").with_columns(
        pl.exclude("column").cast(pl.Float64, strict=False)
    )
