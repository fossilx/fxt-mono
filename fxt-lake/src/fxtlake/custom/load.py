#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlake.custom.load

Reading custom series. Only needs the lake, so any app can use it.

    load_series(lake, "fxew8", "EUR", interval="1HOUR", years=[2024])    time + the series' columns
    load_series(lake, "fxew8", interval="1HOUR")                         same + `symbol`, every symbol
    load_series(lake, "fxew8", interval="1HOUR", wide="mid_close")       time + one column per symbol
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Iterable

import polars as pl

from fxtlake.models import SeriesMeta, get_meta_io
from fxtlake.paths import Lake, PartitionNotFound
from fxtlake.schemas import BAR_TIME

from .registry import get_series

__all__ = ["load_series"]


#!================================================================================(80)
#! main
#!--------------------------------------------------------------------------------(80)
def load_series(lake: Lake, series: str, symbols: str | Iterable[str] | None = None, *,
                interval: str = "1HOUR", years: Iterable[int] | None = None, source: str = "dukascopy",
                wide: str | None = None, allow_failed: bool = False) -> pl.DataFrame:
    """ Rows in time order (within each symbol). Years not in the lake are skipped, but a symbol
        with no files at all is an error. Files whose checks failed are refused unless
        `allow_failed`. A single `symbols` string leaves out the `symbol` column.

        A row's `time` is its bar's OPEN; the value is only known at the close.
    """
    defn = get_series(series)
    one = isinstance(symbols, str)
    syms = [symbols] if one else list(symbols) if symbols is not None else list(defn.out_symbols)
    if bad := [s for s in syms if s not in defn.out_symbols]:
        raise KeyError(f"{defn.name} has no {', '.join(bad)}; it has {', '.join(defn.out_symbols)}")
    wanted = None if years is None else {int(y) for y in years}

    frames = []
    for s in syms:
        found = sorted((k.year, p) for k, p in lake.custom.scan(series=defn.name, source=source, symbol=s, interval=interval)
                       if wanted is None or k.year in wanted)
        if not found:
            raise PartitionNotFound(f"no {defn.name} {s} {interval} files in {lake.custom.root}"
                                    f" (pixi run custom build {defn.name} -y ALL)")
        for _y, p in found:
            if not allow_failed and not get_meta_io().read_meta_as(p, SeriesMeta).passed:
                raise ValueError(f"{p.name} failed its checks (allow_failed=True to read it anyway)")
            frames.append(pl.read_parquet(p, hive_partitioning=False).with_columns(pl.lit(s).alias("symbol")))
    df = pl.concat(frames)
    if wide is not None:
        return df.pivot(on="symbol", index=BAR_TIME, values=wide).sort(BAR_TIME)
    return df.drop("symbol") if one else df.select("symbol", pl.exclude("symbol"))
#-
