#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: trade_manager/p01_rule_baselines

Does trade management matter here? Donchian breakout proposals (and random
proposals at the same rate, as the control) run through a set of rule
policies: fixed target, the v3 triple barrier, trailing stops, breakeven,
partial close, time decay. Before any RL: if every rule lands in the same
place, a learned manager has little room to do better.

    p01_rule_baselines/
    ├── __init__.py         PROJECT (this file)
    ├── config.py           BaselineConfig: symbols, years, source, broker, policies, random seeds (hashed)
    ├── study.py            run_study(lake, cfg) -> BaselineResults (episodes + tables), save / load
    ├── plots.py            plotly figures for the notebook
    ├── cli.py              `pixi run research trade_manager p01_rule_baselines run ...`
    ├── README.md
    ╰── notebooks/
            n01_rule_baselines.ju.py    proposals, policies, results vs random (jupytext percent)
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
#: results are not a data dir: they go to runs/trade_manager/p01_rule_baselines/results/<hash>/
#: (common.results_dir), outside the git-ignored data/ tree
PROJECT = project_from_module(__name__, group=GROUP, data_dirs={
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
