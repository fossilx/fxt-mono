#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual_studies`: shared code + the group declaration

    sessions.py   OpenTime, OPENS, event_times(...) -> one UTC t0 per local trading day
    bars.py       load_minute_bars(...) -> mid OHLC + spread; daily_atr(...) (causal)
    stats.py      wilson(...), agreement_test(...), bh_adjust(...), auc(...), fit_logistic(...)
    results.py    StudyResults: tables + summary, save()/load(), brief() for a reader or an LLM

If another group starts needing any of it, promote it to `fxtlab.research`.
"""

#!================================================================================(80)
#! imports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from fxtlab.research.scopes import group_from_module

__all__ = ["GROUP"]


#!================================================================================(80)
#! expected to be defined
#!--------------------------------------------------------------------------------(80)
GROUP = group_from_module(__name__)
