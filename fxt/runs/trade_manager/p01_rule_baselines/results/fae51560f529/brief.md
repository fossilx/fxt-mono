# trade_manager/p01_rule_baselines `fae51560f529`

- donchian_20_follow on GBPUSD (all years)
- source `ad2c95fc9cd8`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True}
- broker `67c192ade2d3`
- random seeds: 3

## Reading

- best policy on the real proposals: fixed[2R] at -0.028 R per trade (4926 trades, naive t -1.50, hit rate 35%, payoff 1.74)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.025 R per trade on the real proposals, 0.012 on the random ones (policies differ in costs and holding time even without information; only a wider spread on the real proposals says management matters)
- 0 of 7 policies do better on the real proposals than on every random seed (3 seeds)
- fixed[2R] is net positive in 4 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 14566 | -0.038 | -4.076 | 0.428 | 1.236 | 1.149 | 1.015 | 11.150 |
| random | fixed[1R,48b] | 14566 | -0.040 | -4.983 | 0.480 | 0.996 | 1.097 | 0.690 | 9.592 |
| random | fixed[2R] | 14566 | -0.036 | -3.287 | 0.352 | 1.735 | 1.136 | 1.032 | 15.631 |
| random | partial_trail[1R,mid] | 14566 | -0.038 | -4.303 | 0.467 | 1.054 | 1.146 | 1.049 | 11.644 |
| random | time_decay[0:wide,24:mid,48:tight] | 14566 | -0.037 | -4.718 | 0.358 | 1.613 | 1.154 | 0.929 | 8.891 |
| random | trail_only[mid] | 14566 | -0.047 | -11.581 | 0.340 | 1.497 | 1.150 | 0.491 | 3.430 |
| random | trail_only[wide] | 14566 | -0.035 | -4.363 | 0.356 | 1.636 | 1.155 | 0.942 | 9.125 |
| real | breakeven_trail[1R,mid] | 4926 | -0.034 | -2.089 | 0.424 | 1.269 | 1.054 | 1.014 | 9.621 |
| real | fixed[1R,48b] | 4926 | -0.037 | -2.677 | 0.480 | 1.001 | 0.977 | 0.681 | 8.120 |
| real | fixed[2R] | 4926 | -0.028 | -1.502 | 0.354 | 1.743 | 1.022 | 1.018 | 13.732 |
| real | partial_trail[1R,mid] | 4926 | -0.034 | -2.215 | 0.467 | 1.064 | 1.047 | 1.052 | 10.121 |
| real | time_decay[0:wide,24:mid,48:tight] | 4926 | -0.034 | -2.438 | 0.361 | 1.614 | 1.053 | 0.935 | 7.265 |
| real | trail_only[mid] | 4926 | -0.053 | -7.528 | 0.338 | 1.470 | 1.029 | 0.493 | 2.045 |
| real | trail_only[wide] | 4926 | -0.035 | -2.486 | 0.360 | 1.617 | 1.052 | 0.944 | 7.404 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| fixed[2R] | -0.028 | -1.502 | 4926 | -0.036 | -0.062 | -0.005 | 3 | 0.007 | False |
| breakeven_trail[1R,mid] | -0.034 | -2.089 | 4926 | -0.038 | -0.050 | -0.030 | 3 | 0.004 | False |
| partial_trail[1R,mid] | -0.034 | -2.215 | 4926 | -0.038 | -0.048 | -0.026 | 3 | 0.004 | False |
| time_decay[0:wide,24:mid,48:tight] | -0.034 | -2.438 | 4926 | -0.037 | -0.049 | -0.028 | 3 | 0.003 | False |
| trail_only[wide] | -0.035 | -2.486 | 4926 | -0.035 | -0.046 | -0.029 | 3 | 0.000 | False |
| fixed[1R,48b] | -0.037 | -2.677 | 4926 | -0.040 | -0.048 | -0.032 | 3 | 0.003 | False |
| trail_only[mid] | -0.053 | -7.528 | 4926 | -0.047 | -0.053 | -0.041 | 3 | -0.006 | False |
