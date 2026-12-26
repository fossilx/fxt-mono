#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: trade_manager/p02_policy_bandit

Can the conditions at entry tell which management policy will work for a
trade? p01 showed the rule policies average about the same, but disagree a lot
on individual trades: picking the best policy per trade *in hindsight* would
add ~0.7 R per trade. This project tests how much of that a model can get
without hindsight: a contextual bandit that sees entry features and chooses one
of p01's policies (or declines), evaluated walk-forward by year.

If this can't beat the best fixed policy out of sample, a full RL manager
almost certainly can't either; if it can, the RL environment is worth building.

    p02_policy_bandit/
    ├── __init__.py         PROJECT (this file)
    ├── config.py           BanditConfig: which p01 result, model, margin, fold layout (hashed)
    ├── study.py            build_dataset, run_bandit -> BanditResults (decisions + tables), save / load
    ├── plots.py            plotly figures for the notebook
    ├── cli.py              `pixi run research trade_manager p02_policy_bandit run ...`
    ├── README.md
    ╰── notebooks/
            n01_policy_bandit.ju.py     dataset, walk-forward results, what the model picks (jupytext percent)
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
#: results go to runs/trade_manager/p02_policy_bandit/results/<hash>/ (common.results_dir)
PROJECT = project_from_module(__name__, group=GROUP, data_dirs={
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
