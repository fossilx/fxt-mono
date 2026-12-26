"""
`fxtlab.research.components.backtests`

Backtests turn sized predictions into trades after costs. A backtest is a
`backtest` component whose implementation is `(rows, cfg) -> rows + cost,
gross, net` (all log-return units, per row).

    base.py     BacktestConfig, TRADE_COLUMNS
    simple.py   backtest/simple@1 (half spreads at entry/exit + slippage + commission)
"""

from .base import TRADE_COLUMNS, BacktestConfig
from .simple import SimpleBacktest

__all__ = ["TRADE_COLUMNS", "BacktestConfig", "SimpleBacktest"]
