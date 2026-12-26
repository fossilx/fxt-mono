#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlake.custom.registry

Every custom series in the lake. The key is the `series=` folder.

Never edit the parameters of a series that has been built: add a new name instead.
fxt-lake/tests/custom pins each definition's hash, so an accidental edit fails there.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from .base import SeriesDef
from .indices import CurrencyIndexDef

__all__ = ["SERIES", "get_series"]


#!================================================================================(80)
#! main
#!--------------------------------------------------------------------------------(80)
SERIES: dict[str, SeriesDef] = {s.name: s for s in [
    CurrencyIndexDef(
        name="fxew8",
        description="equal-weighted index of each of the 8 majors against the other 7",
        #! round numbers near the rates of early January 2013 (the first year in the lake), so
        #! the indices start near 100. Arbitrary: they only decide which level is called 100.
        reference={"EUR": 1.32, "USD": 1.0, "JPY": 0.0115, "GBP": 1.62,
                   "CHF": 1.09, "AUD": 1.04, "CAD": 1.005, "NZD": 0.83},
        pairs=(
            "EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF", "USDJPY",
            "EURAUD", "EURCAD", "EURCHF", "EURGBP", "EURJPY", "EURNZD",
            "GBPAUD", "GBPCAD", "GBPCHF", "GBPJPY", "GBPNZD",
            "AUDCAD", "AUDCHF", "AUDJPY", "AUDNZD",
            "NZDCAD", "NZDCHF", "NZDJPY",
            "CADCHF", "CADJPY",
            "CHFJPY",
        ),
    ),
]}


def get_series(name: str) -> SeriesDef:
    try:
        return SERIES[name.lower()]
    except KeyError:
        raise KeyError(f"unknown series {name!r}; known: {', '.join(SERIES)}") from None
#-
