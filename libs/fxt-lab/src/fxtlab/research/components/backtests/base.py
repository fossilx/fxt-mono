"""
`fxtlab.research.components.backtests.base`
"""

from __future__ import annotations

import polars as pl

from fxtlab.research.core import ComponentConfig

__all__ = ["TRADE_COLUMNS", "BacktestConfig"]

#: columns a backtest adds
TRADE_COLUMNS = ("cost", "gross", "net")


class BacktestConfig(ComponentConfig):
    """ Unregistered base for backtests. """

    def run_trades(self, rows: pl.DataFrame) -> pl.DataFrame:
        out = self.call(rows)
        if missing := [c for c in TRADE_COLUMNS if c not in out.columns]:
            raise ValueError(f"{self.typeid()} didn't add {missing}")
        return out
