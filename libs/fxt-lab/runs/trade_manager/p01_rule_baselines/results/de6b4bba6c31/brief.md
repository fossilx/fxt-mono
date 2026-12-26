# trade_manager/p01_rule_baselines `de6b4bba6c31`

- donchian_20_follow on USDJPY (all years)
- source `ad2c95fc9cd8`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True}
- broker `67c192ade2d3`
- random seeds: 3

## Reading

- best policy on the real proposals: fixed[2R] at +0.022 R per trade (5103 trades, naive t +1.19, hit rate 37%, payoff 1.74)
- the best policy is positive but not distinguishable from zero (naive t < 2, and trades overlap)
- management spread: best minus worst policy = 0.057 R per trade on the real proposals, 0.041 on the random ones (policies differ in costs and holding time even without information; only a wider spread on the real proposals says management matters)
- 2 of 7 policies do better on the real proposals than on every random seed (3 seeds)
- WARNING: some policy is profitable on random proposals; check the simulator before trusting anything else
- fixed[2R] is net positive in 5 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 15060 | 0.011 | 1.116 | 0.451 | 1.243 | 0.833 | 0.983 | 11.738 |
| random | fixed[1R,48b] | 15060 | -0.023 | -2.936 | 0.489 | 0.993 | 0.756 | 0.672 | 9.935 |
| random | fixed[2R] | 15060 | -0.001 | -0.071 | 0.369 | 1.708 | 0.798 | 0.997 | 16.477 |
| random | partial_trail[1R,mid] | 15060 | 0.005 | 0.569 | 0.479 | 1.098 | 0.829 | 1.025 | 12.225 |
| random | time_decay[0:wide,24:mid,48:tight] | 15060 | 0.013 | 1.610 | 0.380 | 1.693 | 0.832 | 0.916 | 9.326 |
| random | trail_only[mid] | 15060 | -0.026 | -6.051 | 0.352 | 1.608 | 0.823 | 0.492 | 2.955 |
| random | trail_only[wide] | 15060 | 0.016 | 1.886 | 0.377 | 1.721 | 0.833 | 0.938 | 9.817 |
| real | breakeven_trail[1R,mid] | 5103 | 0.004 | 0.240 | 0.446 | 1.251 | 0.781 | 1.000 | 10.386 |
| real | fixed[1R,48b] | 5103 | -0.007 | -0.504 | 0.497 | 0.998 | 0.695 | 0.668 | 8.722 |
| real | fixed[2R] | 5103 | 0.022 | 1.186 | 0.373 | 1.741 | 0.741 | 1.000 | 14.980 |
| real | partial_trail[1R,mid] | 5103 | 0.007 | 0.466 | 0.484 | 1.082 | 0.779 | 1.035 | 10.882 |
| real | time_decay[0:wide,24:mid,48:tight] | 5103 | 0.014 | 0.980 | 0.381 | 1.686 | 0.779 | 0.935 | 7.921 |
| real | trail_only[mid] | 5103 | -0.035 | -5.044 | 0.341 | 1.600 | 0.766 | 0.496 | 2.073 |
| real | trail_only[wide] | 5103 | 0.013 | 0.909 | 0.380 | 1.689 | 0.782 | 0.950 | 8.155 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| fixed[2R] | 0.022 | 1.186 | 5103 | -0.001 | -0.010 | 0.015 | 3 | 0.023 | True |
| time_decay[0:wide,24:mid,48:tight] | 0.014 | 0.980 | 5103 | 0.013 | -0.001 | 0.022 | 3 | 0.001 | False |
| trail_only[wide] | 0.013 | 0.909 | 5103 | 0.016 | -0.002 | 0.027 | 3 | -0.003 | False |
| partial_trail[1R,mid] | 0.007 | 0.466 | 5103 | 0.005 | 0.001 | 0.008 | 3 | 0.002 | False |
| breakeven_trail[1R,mid] | 0.004 | 0.240 | 5103 | 0.011 | 0.002 | 0.016 | 3 | -0.007 | False |
| fixed[1R,48b] | -0.007 | -0.504 | 5103 | -0.023 | -0.034 | -0.017 | 3 | 0.016 | True |
| trail_only[mid] | -0.035 | -5.044 | 5103 | -0.026 | -0.037 | -0.017 | 3 | -0.009 | False |
