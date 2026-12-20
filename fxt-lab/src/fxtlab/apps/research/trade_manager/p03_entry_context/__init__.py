#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research project: trade_manager/p03_entry_context

With management frozen (breakeven-then-trail; p01/p02 found the choice matters
little), can classic chart context at entry separate the proposals that work from
the ones that don't? Context = the trend on hourly, 4-hour and daily bars, and the
nearest support / resistance zones ahead of and behind the trade.

Two kinds of evidence, both on real proposals and on random ones (the control):

1. **Pre-registered hypotheses** (H1-H5): simple group comparisons a trader would
   recognize (with-trend vs counter-trend, room to the next zone, a strong level behind).
2. **A walk-forward filter**: a model predicts each proposal's net R and declines
   the ones below a margin; judged by whether accepted proposals beat declined ones.
   Run with the old entry features and with the context features added, so the
   value of the new features is measured directly.

    p03_entry_context/
    ├── __init__.py         PROJECT (this file)
    ├── config.py           EntryContextConfig (hashed), HYPOTHESES
    ├── study.py            build_dataset, run_context -> ContextResults (hypotheses, buckets, filter), save / load
    ├── plots.py            plotly figures for the notebook
    ├── cli.py              `pixi run research trade_manager p03_entry_context run ...`
    ├── README.md           design + the pre-registration for the confirmation run
    ╰── notebooks/
            n01_entry_context.ju.py     features, hypotheses, buckets, filter (jupytext percent)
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
#: results go to runs/trade_manager/p03_entry_context/results/<hash>/ (common.results_dir)
PROJECT = project_from_module(__name__, group=GROUP, data_dirs={
    "scratch": DataDir("notebook scratch; nothing depends on it"),
})
