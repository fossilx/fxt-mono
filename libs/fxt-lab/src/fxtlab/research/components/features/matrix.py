#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.features.matrix`

From stored long features to model inputs (feature library spec §8, bar kind).

    long = load_features(research, features_key, ds)
    wide = to_wide(long, cfg.specs())             # symbol, bar_time, one column per name (spec dtypes)
    X    = features_at(labels, wide)              # labels + feature_time + every feature column

`features_at` is a **backward as-of join** per symbol: each row gets the latest
`bar_time <= t0`, never a later one, and nothing older than `tolerance`
(beyond it the features are null). Events built from the same bars have
`t0 == bar_time`, so the match is exact. Row order is kept.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta

import polars as pl

from fxtlab.research.core import Kind, Research, SymbolKey, read_artifact

from .base import FeatureSpec

__all__ = ["features_at", "load_features", "to_wide"]


def load_features(research: Research, key: str, ds: SymbolKey) -> pl.DataFrame:
    """ The long feature table of one group artifact for one symbol (every year). """
    df, _ = read_artifact(research, Kind.FEATURE_GROUP, key, ds)
    return df


def to_wide(long: pl.DataFrame, specs: Iterable[FeatureSpec]) -> pl.DataFrame:
    """ symbol, bar_time + one column per spec, in spec order, cast to the spec's dtype.
        A feature absent at a bar is null there. """
    specs = list(specs)
    names = [s.name for s in specs]
    if unknown := sorted(set(long["name"].unique()) - set(names)):
        raise ValueError(f"long table has features the specs don't list: {unknown}")
    keys = long.select("symbol", "bar_time").unique().sort("symbol", "bar_time")
    out = keys
    for s in specs:
        col = "value_str" if s.dtype == "category" else "value"
        part = long.filter(pl.col("name") == s.name).select("symbol", "bar_time", pl.col(col).alias(s.name))
        out = out.join(part, on=["symbol", "bar_time"], how="left")
    return out.with_columns(pl.col(s.name).cast(s.polars_dtype) for s in specs)


def features_at(rows: pl.DataFrame, wide: pl.DataFrame, *, time_col: str = "t0",
                tolerance: timedelta = timedelta(hours=1)) -> pl.DataFrame:
    """ rows (symbol, `time_col`, ...) + the latest feature row with bar_time <= time_col,
        per symbol, within `tolerance`. Adds `feature_time`. Row order kept. """
    for c in ("symbol", time_col):
        if c not in rows.columns:
            raise ValueError(f"rows need a {c!r} column")
    clash = (set(wide.columns) - {"symbol", "bar_time"}) & set(rows.columns)
    if clash:
        raise ValueError(f"feature names clash with row columns: {sorted(clash)}")
    left = rows.with_row_index("_row").sort(time_col)          # both sides sorted by time (asof needs it)
    right = wide.rename({"bar_time": "feature_time"}).sort("feature_time")
    joined = left.join_asof(right, left_on=time_col, right_on="feature_time", by="symbol",
                            strategy="backward", tolerance=tolerance, check_sortedness=False)
    return joined.sort("_row").drop("_row")


