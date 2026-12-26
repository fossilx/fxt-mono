#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: manual/p01_sr_zones

Support/resistance the way a chartist draws it: swing pivots (zigzag), price
levels where several pivots line up, widened into zones and ranked by how
often and how recently price turned there. Then the question that matters:
when price comes back to a zone, does it hold more often than at a random
level of the same width?

    p01_sr_zones/
    ├── __init__.py         PROJECT (this file)
    ├── sr.py               zones_at, zone_tests, random_zones
    ├── README.md           question, hypothesis, status
    ╰── notebooks/
            n01_sr_zones.marimo.py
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
