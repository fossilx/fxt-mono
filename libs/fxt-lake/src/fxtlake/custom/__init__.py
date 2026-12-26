#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlake.custom

lake/custom: our own time series, available to every project and app.

    series=fxew8/source=dukascopy/symbol=EUR/interval=1HOUR/year=2024/fxew8-EUR-2024.parquet

    from fxtlake.custom import load_series
    eur = load_series(lake, "fxew8", "EUR", interval="1HOUR", years=[2023, 2024])
    all8 = load_series(lake, "fxew8", interval="1HOUR")       # every symbol, with a `symbol` column

What belongs here (otherwise: lake/derived, a feature group, or a runs/ scope)
    - the definition is settled, not still being tuned
    - more than one project or app needs it
    - you'd chart it like an instrument (a per-pair indicator is a feature group)

Rules
    - A name means one definition, forever. Different parameters = a new name.
      A bug fix in the method = bump its TRANSFORM version (files become stale).
    - Every file stores its definition and the sha256 of every input (SeriesMeta).

Adding a series
    new parameters for an existing method   one more entry in SERIES (registry.py)
    a new method                            subclass SeriesDef (base.py), then register it

    base.py       SeriesDef: what a series declares
    indices.py    CurrencyIndexDef: equal-weighted currency indices
    registry.py   SERIES: every registered series
    build.py      up-to-date state, build + checks + stamp
    load.py       load_series
    check.py      check_series: is every registered series complete? (pixi run lake-check)
"""
from .base import SeriesDef
from .build import SeriesRun, run_series, series_state, source_years
from .check import check_series
from .indices import CurrencyIndexDef
from .load import load_series
from .registry import SERIES, get_series

__all__ = [
    "SERIES", "CurrencyIndexDef", "SeriesDef", "SeriesRun",
    "check_series", "get_series", "load_series", "run_series", "series_state", "source_years",
]
