#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual`: shared code + the group declaration

    bars.py       load_bars(...) -> mid OHLC from the lake; atr(...) (causal)
    pivots.py     zigzag(...) -> swing pivots with their confirmation time
    outcomes.py   forward_moves(...) -> what price did after each event
    strength.py   custom currency strength indices from all pairs (least squares)

If another group starts needing any of it, promote it to `fxtlab.research`.
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from fxtlab.research.scopes import DataDir, group_from_module

from .strength import StrengthKey

__all__ = ["GROUP"]


#!================================================================================(80)
#! expected to be defined
#!--------------------------------------------------------------------------------(80)
GROUP = group_from_module(__name__, data_dirs={
    "pivots": DataDir("cached zigzag pivot tables, free-form while the format settles"),
    "strength": DataDir("currency strength indices, one file per year per config hash", key=StrengthKey),
})
