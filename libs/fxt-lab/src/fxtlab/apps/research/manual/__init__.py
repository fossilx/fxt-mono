#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group: manual

Can the things a discretionary (chart-reading) trader looks at be computed
mechanically, without peeking ahead, and do they carry any edge once they are?

    manual/
    ├── __init__.py             this file
    ├── common/                 GROUP + code shared by the projects below
    │   ├── bars.py             load mid bars from the lake, causal ATR
    │   ├── pivots.py           zigzag swing pivots (the base of everything here)
    │   ├── outcomes.py         forward moves after an event, for any project
    │   ╰── strength.py         currency strength indices built from every pair
    ├── p01_sr_zones/           support/resistance lines and zones from clustered pivots
    ├── p02_change_points/      regime/trend breaks: online BOCPD vs offline segmentation
    ├── p03_abc_patterns/       basic Elliott A-B-C corrections from pivots + Fibonacci rules
    ├── p04_currency_strength/  per-currency strength indices; which currency drives a pair's move
    ╰── p05_wicktator/          a Telegram channel's index calls and pair setups vs our data

Ground rules for every project in the group:

- Every pivot, zone, change point and pattern carries the time it became
  *known* (`confirm_idx` / `confirm_time`), not only the time it refers to.
  A swing high is drawn at its peak but is only known once price has
  reversed by the threshold; tests must start from the confirmation.
- The swing threshold (percent or ATR multiple) drives all three projects.
  Sweep it; don't tune it on the years you report.
- Compare each signal with a matched random baseline before believing it.
"""
