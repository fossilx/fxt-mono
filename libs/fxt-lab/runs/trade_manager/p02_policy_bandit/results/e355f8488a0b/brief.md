# trade_manager/p02_policy_bandit `e355f8488a0b`

- gbm bandit on p01 55f8f943a624 (margin +0 R)
- kinds: real, random

## Reading

- [real] best fixed policy (chosen on training years): +0.006 R per proposal (t +0.26, 3706 proposals, 8 test years)
- [real] select: +0.003 R per proposal, -0.003 vs best_fixed (paired t -0.24: not distinguishable from best_fixed); better in 5 of 8 years
- [real] select_decline: accepts 81%, +0.010 R per proposal (t +0.54); under best_fixed, accepted beat declined by +0.018 R (t +0.43: no selection skill: it trades less, not better)
- [real] gate: accepts 58%, +0.009 R per proposal (t +0.59); under best_fixed, accepted beat declined by +0.024 R (t +0.63: no selection skill: it trades less, not better)
- [random] best fixed policy (chosen on training years): -0.013 R per proposal (t -1.08, 10795 proposals, 8 test years)
- [random] select: -0.026 R per proposal, -0.013 vs best_fixed (paired t -1.62: not distinguishable from best_fixed); better in 2 of 8 years
- [random] select_decline: accepts 72%, -0.009 R per proposal (t -0.88); under best_fixed, accepted beat declined by +0.029 R (t +1.05: no selection skill: it trades less, not better)
- [random] gate: accepts 51%, +0.004 R per proposal (t +0.48); under best_fixed, accepted beat declined by +0.044 R (t +1.74: no selection skill: it trades less, not better)
- note: when the fixed policy loses on average, declining everything (0 R) beats it; a decline variant only shows skill through its accepted-vs-declined gap
- entry features don't pick the policy better than a fixed choice, on real or random proposals: no case yet for a learned manager on these inputs

## Summary

| kind | variant | proposals | accept_rate | net_r | t_clu | net_r_per_trade | diff_vs_best_fixed | t_diff | gap | t_gap | years_better | years |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| random | best_fixed | 10795 | 1.000 | -0.013 | -1.075 | -0.013 | 0.000 | nan | None | None | 0 | 8 |
| random | gate | 10795 | 0.510 | 0.004 | 0.478 | 0.009 | 0.017 | 2.118 | 0.044 | 1.738 | 7 | 8 |
| random | select | 10795 | 1.000 | -0.026 | -2.294 | -0.026 | -0.013 | -1.615 | None | None | 2 | 8 |
| random | select_decline | 10795 | 0.718 | -0.009 | -0.880 | -0.013 | 0.003 | 0.361 | 0.029 | 1.048 | 4 | 8 |
| real | best_fixed | 3706 | 1.000 | 0.006 | 0.257 | 0.006 | 0.000 | nan | None | None | 0 | 8 |
| real | gate | 3706 | 0.576 | 0.009 | 0.590 | 0.016 | 0.004 | 0.270 | 0.024 | 0.629 | 5 | 8 |
| real | select | 3706 | 1.000 | 0.003 | 0.128 | 0.003 | -0.003 | -0.242 | None | None | 5 | 8 |
| real | select_decline | 3706 | 0.805 | 0.010 | 0.543 | 0.013 | 0.005 | 0.348 | 0.018 | 0.433 | 5 | 8 |

## Hindsight references

| kind | best_fixed | gate | select | select_decline | hindsight_single_r | oracle_r |
|---|---|---|---|---|---|---|
| random | -0.013 | 0.004 | -0.026 | -0.009 | -0.000 | 0.668 |
| real | 0.006 | 0.009 | 0.003 | 0.010 | 0.036 | 0.704 |

## By year (real)

| variant | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|---|---|---|
| best_fixed | -0.015 | -0.011 | -0.074 | -0.022 | 0.133 | 0.063 | 0.017 | -0.044 |
| gate | -0.049 | -0.002 | 0.005 | -0.043 | 0.058 | 0.071 | 0.071 | -0.040 |
| select | -0.041 | 0.041 | -0.036 | -0.013 | 0.078 | 0.072 | -0.038 | -0.038 |
| select_decline | -0.035 | 0.034 | -0.017 | -0.010 | 0.050 | 0.064 | 0.012 | -0.016 |

## By year (random)

| variant | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|---|---|---|
| best_fixed | -0.004 | 0.046 | -0.014 | -0.047 | 0.003 | -0.038 | 0.001 | -0.050 |
| gate | 0.010 | 0.026 | 0.017 | -0.018 | 0.027 | -0.030 | 0.012 | -0.007 |
| select | -0.006 | 0.006 | -0.009 | -0.061 | -0.019 | -0.070 | 0.025 | -0.069 |
| select_decline | -0.005 | 0.005 | 0.008 | -0.039 | -0.002 | -0.046 | 0.042 | -0.036 |
