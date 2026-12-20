#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: manual/p03_abc_patterns

Basic Elliott A-B-C (zigzag) corrections, found mechanically: zigzag pivots,
every run of four that fits the Fibonacci proportions, ranked by how close
they are to the textbook ratios. Then: after a down ABC completes (and is
*known* to have completed), does price go up more than after any other swing
low of the same size?

    p03_abc_patterns/
    ├── __init__.py         PROJECT (this file)
    ├── abc.py              AbcRules, find_abc
    ├── README.md
    ╰── notebooks/
            n01_abc_patterns.marimo.py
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
