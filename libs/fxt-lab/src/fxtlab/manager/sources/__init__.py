#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.sources`: proposal sources

A source turns hourly bars into a proposals table (fxtlab.manager.contract). Each
is a hashed config plus a pure function `(hours, cfg, symbol) -> proposals`:

    bar.py            BarSourceConfig: interval, ATR stop, side rule, trend filter (shared by the three below)
    donchian.py       DonchianConfig, donchian_proposals: channel breakout (trend-following)
    classic.py        MACrossConfig (EMA crossover, trend-following), RSIRevertConfig (RSI leaves
                      an extreme zone, mean reversion)
    random_entry.py   RandomEntryConfig, random_proposals: same rate, random side, no information
    session_box.py    SessionBoxConfig, session_box_proposals(md, cfg): break of a local-time box
                      (Asian range / London open). Reads 1MIN bars, so it takes a MarketData and
                      isn't in SOURCES / build_proposals

    build_proposals(hours, cfg, symbol)   -> proposals from any registered source config
    BarSource                             -> pydantic type: any bar source, chosen by its `kind`
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

import polars as pl
from pydantic import Field

from .bar import BarSourceConfig
from .base import SourceConfig
from .classic import MACrossConfig, RSIRevertConfig, ma_cross_proposals, rsi_revert_proposals
from .donchian import DonchianConfig, donchian_proposals
from .random_entry import RandomEntryConfig, random_proposals
from .session_box import SessionBoxConfig, session_box_proposals, session_boxes

__all__ = [
    "SourceConfig", "BarSourceConfig", "DonchianConfig", "donchian_proposals", "MACrossConfig",
    "ma_cross_proposals", "RSIRevertConfig", "rsi_revert_proposals", "RandomEntryConfig", "random_proposals",
    "SessionBoxConfig", "session_box_proposals", "session_boxes",
    "SOURCES", "BAR_SOURCES", "BarSource", "build_proposals",
]

SOURCES: dict[type[SourceConfig], Callable[..., pl.DataFrame]] = {
    DonchianConfig: donchian_proposals,
    MACrossConfig: ma_cross_proposals,
    RSIRevertConfig: rsi_revert_proposals,
    RandomEntryConfig: random_proposals,
}

#: kind -> config class, for the bar sources (the ones a study can use as its entry)
BAR_SOURCES: dict[str, type[BarSourceConfig]] = {"donchian": DonchianConfig, "ma_cross": MACrossConfig,
                                                 "rsi_revert": RSIRevertConfig}

BarSource = Annotated[DonchianConfig | MACrossConfig | RSIRevertConfig, Field(discriminator="kind")]


def build_proposals(hours: pl.DataFrame, cfg: SourceConfig, symbol: str) -> pl.DataFrame:
    try:
        fn = SOURCES[type(cfg)]
    except KeyError:
        raise TypeError(f"no source registered for {type(cfg).__name__}") from None
    return fn(hours, cfg, symbol)
