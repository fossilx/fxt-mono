#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: examples/p03_components

Goal: demonstrate the component system in `fxtlab.research`: the catalog, each
built component (sampler, labeler + side rules, weighting, feature group) run
in memory with `preview()`, and how config hashes / artifact keys chain.

## cli: not needed

## notebooks
- n01_components.marimo.py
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
