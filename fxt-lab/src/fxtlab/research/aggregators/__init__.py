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
    moves.py    buy-side move scan: windows above n pips, followed through the ticks to the move's end
"""

from .grid import FX_TZ, WEEK_LENGTH, fx_week_opens, grid_starts, grid_windows, lake_grid_windows, scan_ticks
from .moves import TickArrays, buy_moves, lake_buy_moves, lake_ticks, pip_size

__all__ = [
    "FX_TZ", "WEEK_LENGTH", "fx_week_opens", "grid_starts", "grid_windows", "lake_grid_windows", "scan_ticks",
    "TickArrays", "buy_moves", "lake_buy_moves", "lake_ticks", "pip_size",
]
