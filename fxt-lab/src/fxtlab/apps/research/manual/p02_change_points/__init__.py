#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: manual/p02_change_points

A chartist says "the trend broke" or "it's gone quiet". Change point
detection says the same thing with numbers: where did the mean (trend) or the
variance (volatility) of returns, or the slope of price, change? The online
method (BOCPD) only uses the past; the offline one (binary segmentation) sees
the whole series and is the yardstick for how late the online one is.

    p02_change_points/
    ├── __init__.py         PROJECT (this file)
    ├── changepoints.py     bocpd, online_changes, binseg, segments_frame
    ├── README.md
    ╰── notebooks/
            n01_change_points.marimo.py
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from fxtlab.research.scopes import DataDir, project_from_module

from ..common import GROUP

__all__ = ["PROJECT"]


#!================================================================================(80)
#! expected/required
#!--------------------------------------------------------------------------------(80)
PROJECT = project_from_module(__name__, group=GROUP, data_dirs={
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
