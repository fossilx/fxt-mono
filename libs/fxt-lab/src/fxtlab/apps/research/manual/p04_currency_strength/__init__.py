#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: manual/p04_currency_strength

Custom per-currency strength indices built from all 28 major pairs, the
mechanical version of reading currency indices on a chart: which currencies
are trending, which counter currencies are driving the move, and whether the
strong-vs-weak pair is moving the same way.

    p04_currency_strength/
    ├── __init__.py         PROJECT (this file)
    ├── cli.py              build / show stored indices
    ├── README.md
    ╰── notebooks/
            n01_strength_indices.marimo.py

The index code and its storage live in the group (`manual.common.strength`,
data in runs/manual/common/data/strength/) so other manual projects can read
the indices too.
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
