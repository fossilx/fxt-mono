#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.aggregators`

Aggregators summarise market data over windows into tables for statistics and
exploration. Plain functions, not registered pipeline components: they have no
table contract, hashing or storage.

    grid.py     grid windows: every dt a window of length duration, inside the FX week, from ticks
    moves.py    move scan (buy, sell or both): windows beyond n pips, followed through the ticks to the
                move's end; `label_windows` turns the moves into "is a move coming?" labels
"""

from .grid import (
    FX_TZ,
    WEEK_LENGTH,
    add_range_threshold,
    fx_week_opens,
    grid_starts,
    grid_windows,
    lake_grid_windows,
    scan_ticks,
)
from .moves import (
    Side,
    TickArrays,
    buy_moves,
    label_windows,
    lake_buy_moves,
    lake_moves,
    lake_ticks,
    pip_size,
    scan_moves,
    sell_moves,
)

__all__ = [
    "FX_TZ", "WEEK_LENGTH", "add_range_threshold", "fx_week_opens", "grid_starts", "grid_windows",
    "lake_grid_windows", "scan_ticks",
    "Side", "TickArrays", "buy_moves", "label_windows", "lake_buy_moves", "lake_moves", "lake_ticks", "pip_size",
    "scan_moves", "sell_moves",
]
