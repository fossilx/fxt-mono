#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group: manual_studies

Event studies for discretionary trading: pick a market moment (a session open,
a news time, ...), line up every day's version of it, and measure in a
consistent way what happened before and after. The question is always "is
there a repeatable pattern here, and does it survive costs and a holdout?"

    manual_studies/
    ├── __init__.py             this file
    ├── common/                 GROUP + code shared by the studies below
    │   ├── sessions.py         open times in local time (DST aware) -> UTC event times
    │   ├── bars.py             1MIN mid bars + spread from the lake, daily ATR (causal)
    │   ├── stats.py            Wilson CIs, permutation tests, BH correction, AUC, logistic fit
    │   ╰── results.py          StudyResults: a structured, saveable result (summary.json + brief.md)
    ╰── p01_breakouts/          session-open breakouts: pre-window state vs post-window moves

Ground rules for every study in the group:

- Features only use bars that close before the event time t0. Outcomes start at t0.
- Bins, thresholds and models are fitted on the training years only; the
  holdout years are scored once with what the training years chose.
- Every hypothesis lands in one tests table with a p-value from a
  shuffled-date baseline, and is Benjamini-Hochberg corrected as a family.
- Report costs (the bar spread) next to every "edge".
"""
