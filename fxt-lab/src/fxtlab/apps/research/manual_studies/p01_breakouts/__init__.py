#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: manual_studies/p01_breakouts

Session-open event study: for every trading day, take a configurable "open"
time (London 08:00 local, ...), describe the pre-window (return, range,
realized vol, the box, the same for other pairs), measure the post-window
(forward returns, MFE/MAE, time to hit +-X pips, box breaks), and test whether
the pre-window says anything about the post-window that survives a holdout,
multiple testing, a shuffled-date baseline and the spread.

    p01_breakouts/
    ├── __init__.py         PROJECT (this file)
    ├── config.py           BreakoutConfig: symbols, open, windows, horizons, rigor settings (hashed)
    ├── events.py           build_events(...): one row per (symbol, day) with pre features + outcomes
    ├── analysis.py         conditional probabilities, persistence, hit rates, box breaks, model, costs
    ├── study.py            run_study(lake, cfg) -> BreakoutStudy (everything above, one call)
    ├── scan.py             time-of-day scan: every slot (x weekday) as a candidate open, ranked
    ├── plots.py            plotly figures for the notebook (and batch reports later)
    ├── cli.py              `pixi run research manual_studies p01_breakouts run ...`
    ├── README.md
    ╰── notebooks/
            n01_breakouts.ju.py     one open in depth (jupytext percent; pair it with an .ipynb in JupyterLab)
            n02_time_scan.ju.py     which times of day are worth a study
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
    "results": DataDir("StudyResults folders, one per config hash (summary.json, brief.md, tables)"),
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
