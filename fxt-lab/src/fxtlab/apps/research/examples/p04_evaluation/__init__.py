#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: examples/p04_evaluation

Goal: a full strategy evaluation in one notebook, in stages: the target data,
the pipeline steps (events, labels, weights, features), the dataset, and a
walk-forward comparison of models, with a plot at each stage. Template for
project notebooks.

## cli: not needed

## notebooks
- n01_evaluation.marimo.py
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
