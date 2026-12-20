# trade_manager/p02_policy_bandit `18193b68ed0a`

- gbm bandit on p01 7ae4f1c9538f (margin +0 R)
- kinds: real, random

## Reading

- [real] best fixed policy (chosen on training years): -0.035 R per proposal (t -2.57, 22071 proposals, 8 test years)
- [real] select: -0.041 R per proposal, -0.006 vs best_fixed (paired t -0.89: not distinguishable from best_fixed); better in 2 of 8 years
- [real] select_decline: accepts 50%, -0.016 R per proposal (t -2.18); under best_fixed, accepted beat declined by +0.034 R (t +1.52: no selection skill: it trades less, not better)
- [real] gate: accepts 36%, -0.003 R per proposal (t -0.46); under best_fixed, accepted beat declined by +0.041 R (t +1.80: no selection skill: it trades less, not better)
- [random] best fixed policy (chosen on training years): -0.036 R per proposal (t -6.05, 64584 proposals, 8 test years)
- [random] select: -0.036 R per proposal, -0.000 vs best_fixed (paired t -0.06: not distinguishable from best_fixed); better in 5 of 8 years
- [random] select_decline: accepts 40%, -0.011 R per proposal (t -2.98); under best_fixed, accepted beat declined by +0.020 R (t +1.76: no selection skill: it trades less, not better)
- [random] gate: accepts 26%, -0.005 R per proposal (t -1.52); under best_fixed, accepted beat declined by +0.024 R (t +1.90: no selection skill: it trades less, not better)
- note: when the fixed policy loses on average, declining everything (0 R) beats it; a decline variant only shows skill through its accepted-vs-declined gap
- entry features don't pick the policy better than a fixed choice, on real or random proposals: no case yet for a learned manager on these inputs

## Summary

| kind | variant | proposals | accept_rate | net_r | t_clu | net_r_per_trade | diff_vs_best_fixed | t_diff | gap | t_gap | years_better | years |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| random | best_fixed | 64584 | 1.000 | -0.036 | -6.050 | -0.036 | 0.000 | nan | None | None | 0 | 8 |
| random | gate | 64584 | 0.257 | -0.005 | -1.519 | -0.018 | 0.032 | 6.616 | 0.024 | 1.899 | 8 | 8 |
| random | select | 64584 | 1.000 | -0.036 | -6.404 | -0.036 | -0.000 | -0.059 | None | None | 5 | 8 |
| random | select_decline | 64584 | 0.403 | -0.011 | -2.977 | -0.028 | 0.025 | 5.265 | 0.020 | 1.757 | 8 | 8 |
| real | best_fixed | 22071 | 1.000 | -0.035 | -2.567 | -0.035 | 0.000 | nan | None | None | 0 | 8 |
| real | gate | 22071 | 0.363 | -0.003 | -0.463 | -0.009 | 0.031 | 3.018 | 0.041 | 1.801 | 6 | 8 |
| real | select | 22071 | 1.000 | -0.041 | -4.101 | -0.041 | -0.006 | -0.885 | None | None | 2 | 8 |
| real | select_decline | 22071 | 0.497 | -0.016 | -2.177 | -0.031 | 0.019 | 1.830 | 0.034 | 1.518 | 6 | 8 |

## Hindsight references

| kind | best_fixed | gate | select | select_decline | hindsight_single_r | oracle_r |
|---|---|---|---|---|---|---|
| random | -0.036 | -0.005 | -0.036 | -0.011 | -0.030 | 0.662 |
| real | -0.035 | -0.003 | -0.041 | -0.016 | -0.027 | 0.663 |

## By year (real)

| variant | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|---|---|---|
| best_fixed | -0.009 | -0.059 | -0.067 | -0.023 | 0.047 | -0.058 | -0.026 | -0.079 |
| gate | -0.011 | -0.010 | -0.015 | 0.010 | 0.032 | -0.033 | -0.004 | 0.005 |
| select | -0.026 | -0.037 | -0.085 | -0.037 | 0.044 | -0.054 | -0.041 | -0.091 |
| select_decline | -0.010 | -0.009 | -0.056 | -0.004 | 0.035 | -0.038 | -0.021 | -0.021 |

## By year (random)

| variant | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|---|---|---|
| best_fixed | -0.030 | -0.026 | -0.050 | -0.040 | -0.007 | -0.027 | -0.035 | -0.076 |
| gate | 0.006 | -0.011 | -0.015 | -0.001 | 0.006 | -0.009 | -0.001 | -0.013 |
| select | -0.017 | -0.040 | -0.047 | -0.038 | -0.030 | -0.030 | -0.015 | -0.076 |
| select_decline | -0.000 | -0.015 | -0.033 | -0.001 | -0.001 | -0.015 | -0.003 | -0.024 |
