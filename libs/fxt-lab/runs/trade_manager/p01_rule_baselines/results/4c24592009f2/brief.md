# trade_manager/p01_rule_baselines `4c24592009f2`

- donchian_20_follow on EURUSD (all years)
- source `ad2c95fc9cd8`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True}
- broker `67c192ade2d3`
- random seeds: 3

## Reading

- best policy on the real proposals: fixed[1R,48b] at -0.040 R per trade (4882 trades, naive t -2.88, hit rate 48%, payoff 0.99)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.029 R per trade on the real proposals, 0.031 on the random ones (policies differ in costs and holding time even without information; only a wider spread on the real proposals says management matters)
- 1 of 7 policies do better on the real proposals than on every random seed (3 seeds)
- fixed[1R,48b] is net positive in 2 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 14440 | -0.044 | -4.640 | 0.424 | 1.244 | 0.691 | 1.024 | 11.148 |
| random | fixed[1R,48b] | 14440 | -0.048 | -5.880 | 0.476 | 0.996 | 0.622 | 0.700 | 9.549 |
| random | fixed[2R] | 14440 | -0.058 | -5.302 | 0.343 | 1.739 | 0.663 | 1.052 | 15.255 |
| random | partial_trail[1R,mid] | 14440 | -0.040 | -4.391 | 0.460 | 1.083 | 0.690 | 1.061 | 11.612 |
| random | time_decay[0:wide,24:mid,48:tight] | 14440 | -0.028 | -3.548 | 0.363 | 1.623 | 0.690 | 0.931 | 9.043 |
| random | trail_only[mid] | 14440 | -0.042 | -10.655 | 0.342 | 1.523 | 0.680 | 0.494 | 3.362 |
| random | trail_only[wide] | 14440 | -0.027 | -3.412 | 0.361 | 1.641 | 0.691 | 0.947 | 9.333 |
| real | breakeven_trail[1R,mid] | 4882 | -0.042 | -2.601 | 0.422 | 1.256 | 0.651 | 1.018 | 9.939 |
| real | fixed[1R,48b] | 4882 | -0.040 | -2.885 | 0.480 | 0.994 | 0.577 | 0.690 | 8.418 |
| real | fixed[2R] | 4882 | -0.047 | -2.544 | 0.348 | 1.730 | 0.613 | 1.040 | 14.318 |
| real | partial_trail[1R,mid] | 4882 | -0.043 | -2.802 | 0.464 | 1.058 | 0.650 | 1.056 | 10.419 |
| real | time_decay[0:wide,24:mid,48:tight] | 4882 | -0.055 | -4.131 | 0.356 | 1.548 | 0.650 | 0.939 | 7.529 |
| real | trail_only[mid] | 4882 | -0.069 | -10.664 | 0.322 | 1.420 | 0.639 | 0.496 | 2.072 |
| real | trail_only[wide] | 4882 | -0.052 | -3.852 | 0.355 | 1.567 | 0.650 | 0.949 | 7.738 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| fixed[1R,48b] | -0.040 | -2.885 | 4882 | -0.048 | -0.051 | -0.043 | 3 | 0.008 | True |
| breakeven_trail[1R,mid] | -0.042 | -2.601 | 4882 | -0.044 | -0.060 | -0.034 | 3 | 0.002 | False |
| partial_trail[1R,mid] | -0.043 | -2.802 | 4882 | -0.039 | -0.054 | -0.030 | 3 | -0.003 | False |
| fixed[2R] | -0.047 | -2.544 | 4882 | -0.058 | -0.078 | -0.045 | 3 | 0.010 | False |
| trail_only[wide] | -0.052 | -3.852 | 4882 | -0.027 | -0.049 | -0.014 | 3 | -0.025 | False |
| time_decay[0:wide,24:mid,48:tight] | -0.055 | -4.131 | 4882 | -0.028 | -0.049 | -0.014 | 3 | -0.027 | False |
| trail_only[mid] | -0.069 | -10.664 | 4882 | -0.042 | -0.050 | -0.035 | 3 | -0.027 | False |
