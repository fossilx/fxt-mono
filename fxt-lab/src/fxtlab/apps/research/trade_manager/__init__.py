#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group: trade_manager

Trade management studied on its own, before (and independently of) entry
finding. A proposal source says "there may be a trade here"; the manager
decides whether to take it and how to manage it. Library: `fxtlab.manager`.
Spec: claude/2026-12-07-trade-manager-spec.md (project docs).

    trade_manager/
    ├── __init__.py                 this file
    ├── common/                     GROUP (shared code goes here when a second project needs it)
    ├── p01_rule_baselines/         rule policies on Donchian proposals vs random proposals
    ├── p02_policy_bandit/          can entry conditions pick the policy? (contextual bandit, walk-forward)
    ╰── p03_entry_context/          trend + support/resistance at entry, under frozen breakeven-then-trail

Ground rules for every project in the group:

- Every fill is on the bid/ask side it would really execute on; costs are in every number.
- Compare against random proposals with the same frequency and stop rule: the gap
  between real and random is the entry's contribution. Random entries can profit on
  a trending pair (the side with the trend wins), so read them per side; simulator
  leaks are tested on driftless random walks, where nothing may profit.
- The lockbox year (2024) is left out unless asked for.
- Choosing the best of several policies is a selection: judge it by years and
  pairs it wasn't picked on.
"""
