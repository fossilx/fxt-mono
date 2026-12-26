#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.sources.base`: what every source config shares

    cfg.hash     12-hex content hash (type + every field): the proposals' lineage
    cfg.label    short readable id, stored as `source_id` on every proposal
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from typing import ClassVar

import polars as pl
from pydantic import BaseModel, ConfigDict

from fxtlake.core.hashing import content_hash

from ..contract import check_proposals, proposal_id

__all__ = ["SourceConfig", "finish_proposals"]


class SourceConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    version: ClassVar[int] = 1

    @property
    def hash(self) -> str:
        return content_hash(f"manager/{type(self).__name__}@{self.version}", self.model_dump(mode="json"))

    @property
    def label(self) -> str:
        return type(self).__name__


def finish_proposals(df: pl.DataFrame, cfg: SourceConfig, symbol: str) -> pl.DataFrame:
    """ df: time, side, [stop_loss, take_profit, confidence, target_price] -> a checked proposals table. """
    ids = [proposal_id(cfg.hash, symbol, t) for t in df["time"]]
    return check_proposals(df.with_columns(
        pl.Series("proposal_id", ids, dtype=pl.String),
        pl.lit(symbol).alias("symbol"),
        pl.lit(1.0).alias("size"),
        pl.lit(cfg.label).alias("source_id"),
    ))
