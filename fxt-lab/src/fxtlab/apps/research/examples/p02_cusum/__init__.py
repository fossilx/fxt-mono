#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: examples/p02_cusum

Goal: Demonstrate the calcuation/plotting of the cusum sampler.

## cli: not needed

## notebooks
- create 1 marimo notebook that allows the user to select the standard selection
  criteria to identify data from the lake.
- it should then perform the cusum sampler using the `fxt` lib

You can reference the notebook in the project at:

    `research/pooled_pairs_process/tripleb/notebooks/cusum_triple_barrier_marimo.py`

if you want an example.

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
    #! local directories you want available to the project
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
