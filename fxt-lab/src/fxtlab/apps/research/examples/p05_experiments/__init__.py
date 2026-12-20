#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: examples/p05_experiments

Goal: declared experiments. A TOML spec per experiment (experiments/), its
plan (what's built, what's missing), a recorded run, and reading recorded
runs back. The CLI does the same:

    pixi run research experiment plan experiments/<spec>.toml --project examples/p05_experiments
    pixi run research experiment run  experiments/<spec>.toml --project examples/p05_experiments

## cli: not needed

## notebooks
- n01_experiments.marimo.py
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from pathlib import Path

from fxtlab.research.scopes import DataDir, project_from_module

from ..common import GROUP

__all__ = ["EXPERIMENTS", "PROJECT"]

#: the project's experiment specs
EXPERIMENTS = Path(__file__).parent / "experiments"


#!================================================================================(80)
#! expected/required
#!--------------------------------------------------------------------------------(80)
PROJECT = project_from_module(__name__, group=GROUP, data_dirs={
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
