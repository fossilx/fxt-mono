#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
series

Metadata for lake/custom files: our own time series with a fixed, named definition
(fxtlake.custom). One model covers every series; what differs is in `definition`.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from ._registry import DATA_MODELS
from .base import Component, DerivedMeta

__all__ = ["SeriesKey", "SeriesMeta"]


#!================================================================================(80)
#! main
#!--------------------------------------------------------------------------------(80)
class SeriesKey(Component):
    """ Which custom series a file belongs to. Mirrors the partition folders
        (series=/source=/symbol=/interval=).
    """
    series: str      # "fxew8"
    source: str      # "dukascopy": whose data it was built from
    symbol: str      # "EUR"
    interval: str    # "1MIN", "1HOUR"

    def __str__(self) -> str:
        return f"{self.series}/{self.source}/{self.symbol}/{self.interval}"
#

@DATA_MODELS.register("SeriesMeta", 1)
class SeriesMeta(DerivedMeta):
    """ `definition` is the full parameter set the numbers depend on, and
        `definition_hash` its hash: the same series name must always carry the same hash.
    """
    dataset: SeriesKey                             # type: ignore[assignment]
    definition: dict[str, Any]
    definition_hash: str
    rows: int = Field(ge=0)
    timestamp: Literal["open"] = "open"            # a row's time is its bar's open time
    empty_bars: Literal["omitted"] = "omitted"     # no value for a bar = no row
#-
