"""
`fxtlab.research.components.backtests.simple`: backtest/simple@1.

Labels and returns are mid-to-mid; costs are subtracted per trade, in log units:

    cost  = entry_cost + exit_cost                 half spreads (from the dataset's quotes)
            + 2 · slippage_pips · pip / mid_t0     one slip each way
            + commission_bp / 1e4                  per round trip
    gross = size · ret          net = size · (ret − cost)

`pip` defaults to 0.01 for JPY-quoted pairs, else 0.0001. A traded row
without quotes is an error (results never silently ignore a cost).
"""

from __future__ import annotations

import polars as pl
from pydantic import Field

from fxtlab.research.core import component

from .base import BacktestConfig

__all__ = ["SimpleBacktest"]


@component(kind="backtest", name="simple", version=1)
class SimpleBacktest(BacktestConfig):
    """ Half spreads at entry and exit, plus slippage and commission, per round trip. """

    slippage_pips: float = Field(0.2, ge=0, description="per side")
    commission_bp: float = Field(0.0, ge=0, description="per round trip")
    pip_size: float | None = Field(None, gt=0, description="None = 0.01 for *JPY pairs, else 0.0001")


@SimpleBacktest.implementation
def trades(rows: pl.DataFrame, cfg: SimpleBacktest) -> pl.DataFrame:
    traded = rows.filter(pl.col("size") > 0)
    bad = traded.filter(pl.col("entry_cost").is_null() | pl.col("exit_cost").is_null()).height
    if bad:
        raise ValueError(f"{bad} traded rows have no quote for entry or exit")
    pip = (pl.lit(cfg.pip_size) if cfg.pip_size is not None
           else pl.when(pl.col("symbol").str.ends_with("JPY")).then(0.01).otherwise(0.0001))
    cost = (pl.col("entry_cost") + pl.col("exit_cost")
            + 2 * cfg.slippage_pips * pip / pl.col("mid_t0") + cfg.commission_bp / 1e4)
    return rows.with_columns(
        pl.when(pl.col("size") > 0).then(cost).otherwise(0.0).alias("cost"),
        (pl.col("size") * pl.col("ret")).alias("gross"),
    ).with_columns(pl.when(pl.col("size") > 0).then(pl.col("size") * (pl.col("ret") - pl.col("cost")))
                   .otherwise(0.0).alias("net"))
