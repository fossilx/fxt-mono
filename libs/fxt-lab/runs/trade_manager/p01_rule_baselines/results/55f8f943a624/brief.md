# trade_manager/p01_rule_baselines `55f8f943a624`

- donchian_20_follow on EURJPY (all years)
- source `ad2c95fc9cd8`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True}
- broker `67c192ade2d3`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at +0.016 R per trade (5011 trades, naive t +1.01, hit rate 45%, payoff 1.27)
- the best policy is positive but not distinguishable from zero (naive t < 2, and trades overlap)
- management spread: best minus worst policy = 0.047 R per trade on the real proposals, 0.025 on the random ones (policies differ in costs and holding time even without information; only a wider spread on the real proposals says management matters)
- 3 of 7 policies do better on the real proposals than on every random seed (3 seeds)
- breakeven_trail[1R,mid] is net positive in 7 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 14815 | -0.018 | -2.016 | 0.449 | 1.181 | 1.064 | 0.972 | 11.699 |
| random | fixed[1R,48b] | 14815 | -0.035 | -4.421 | 0.482 | 0.998 | 0.991 | 0.676 | 9.931 |
| random | fixed[2R] | 14815 | -0.018 | -1.735 | 0.363 | 1.702 | 1.017 | 1.000 | 16.735 |
| random | partial_trail[1R,mid] | 14815 | -0.022 | -2.519 | 0.476 | 1.053 | 1.063 | 1.005 | 12.157 |
| random | time_decay[0:wide,24:mid,48:tight] | 14815 | -0.012 | -1.525 | 0.374 | 1.620 | 1.073 | 0.913 | 9.283 |
| random | trail_only[mid] | 14815 | -0.037 | -8.792 | 0.339 | 1.597 | 1.094 | 0.490 | 2.949 |
| random | trail_only[wide] | 14815 | -0.011 | -1.381 | 0.371 | 1.646 | 1.070 | 0.932 | 9.676 |
| real | breakeven_trail[1R,mid] | 5011 | 0.016 | 1.006 | 0.449 | 1.268 | 1.005 | 0.977 | 10.466 |
| real | fixed[1R,48b] | 5011 | -0.005 | -0.385 | 0.495 | 1.008 | 0.925 | 0.657 | 8.819 |
| real | fixed[2R] | 5011 | 0.008 | 0.438 | 0.367 | 1.747 | 0.953 | 0.999 | 15.171 |
| real | partial_trail[1R,mid] | 5011 | 0.007 | 0.439 | 0.483 | 1.084 | 1.007 | 1.019 | 10.922 |
| real | time_decay[0:wide,24:mid,48:tight] | 5011 | -0.012 | -0.865 | 0.368 | 1.663 | 1.036 | 0.928 | 7.857 |
| real | trail_only[mid] | 5011 | -0.031 | -4.133 | 0.340 | 1.650 | 1.005 | 0.493 | 2.085 |
| real | trail_only[wide] | 5011 | -0.008 | -0.577 | 0.367 | 1.688 | 1.038 | 0.940 | 8.067 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | 0.016 | 1.006 | 5011 | -0.018 | -0.034 | 0.003 | 3 | 0.034 | True |
| fixed[2R] | 0.008 | 0.438 | 5011 | -0.018 | -0.044 | 0.017 | 3 | 0.026 | False |
| partial_trail[1R,mid] | 0.007 | 0.439 | 5011 | -0.022 | -0.034 | -0.002 | 3 | 0.028 | True |
| fixed[1R,48b] | -0.005 | -0.385 | 5011 | -0.035 | -0.047 | -0.017 | 3 | 0.030 | True |
| trail_only[wide] | -0.008 | -0.577 | 5011 | -0.011 | -0.024 | 0.008 | 3 | 0.003 | False |
| time_decay[0:wide,24:mid,48:tight] | -0.012 | -0.865 | 5011 | -0.012 | -0.025 | 0.006 | 3 | -0.000 | False |
| trail_only[mid] | -0.031 | -4.133 | 5011 | -0.037 | -0.042 | -0.031 | 3 | 0.005 | False |
