# trade_manager/p01_rule_baselines `7efefba35e4c`

- donchian_20_follow on EURGBP (all years)
- source `ad2c95fc9cd8`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True}
- broker `67c192ade2d3`
- random seeds: 3

## Reading

- best policy on the real proposals: fixed[1R,48b] at -0.062 R per trade (4769 trades, naive t -4.36, hit rate 47%, payoff 0.98)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.035 R per trade on the real proposals, 0.023 on the random ones (policies differ in costs and holding time even without information; only a wider spread on the real proposals says management matters)
- 0 of 7 policies do better on the real proposals than on every random seed (3 seeds)
- fixed[1R,48b] is net positive in 2 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 14153 | -0.069 | -7.493 | 0.418 | 1.207 | 1.942 | 1.001 | 11.438 |
| random | fixed[1R,48b] | 14153 | -0.069 | -8.431 | 0.466 | 0.989 | 1.797 | 0.693 | 9.963 |
| random | fixed[2R] | 14153 | -0.074 | -6.793 | 0.344 | 1.681 | 1.874 | 1.024 | 16.201 |
| random | partial_trail[1R,mid] | 14153 | -0.071 | -8.058 | 0.456 | 1.029 | 1.922 | 1.036 | 11.902 |
| random | time_decay[0:wide,24:mid,48:tight] | 14153 | -0.076 | -9.863 | 0.349 | 1.505 | 1.969 | 0.915 | 9.002 |
| random | trail_only[mid] | 14153 | -0.091 | -22.483 | 0.299 | 1.417 | 1.981 | 0.492 | 3.410 |
| random | trail_only[wide] | 14153 | -0.078 | -9.982 | 0.347 | 1.510 | 1.967 | 0.931 | 9.243 |
| real | breakeven_trail[1R,mid] | 4769 | -0.084 | -5.392 | 0.414 | 1.185 | 1.846 | 1.019 | 9.357 |
| real | fixed[1R,48b] | 4769 | -0.062 | -4.363 | 0.472 | 0.984 | 1.709 | 0.684 | 7.970 |
| real | fixed[2R] | 4769 | -0.065 | -3.420 | 0.345 | 1.708 | 1.807 | 1.023 | 13.764 |
| real | partial_trail[1R,mid] | 4769 | -0.079 | -5.242 | 0.457 | 1.005 | 1.841 | 1.050 | 9.872 |
| real | time_decay[0:wide,24:mid,48:tight] | 4769 | -0.096 | -7.237 | 0.345 | 1.446 | 1.877 | 0.934 | 6.861 |
| real | trail_only[mid] | 4769 | -0.096 | -14.386 | 0.311 | 1.304 | 1.753 | 0.497 | 1.856 |
| real | trail_only[wide] | 4769 | -0.096 | -7.243 | 0.345 | 1.448 | 1.872 | 0.942 | 6.977 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| fixed[1R,48b] | -0.062 | -4.363 | 4769 | -0.069 | -0.075 | -0.059 | 3 | 0.007 | False |
| fixed[2R] | -0.065 | -3.420 | 4769 | -0.073 | -0.094 | -0.060 | 3 | 0.009 | False |
| partial_trail[1R,mid] | -0.079 | -5.242 | 4769 | -0.071 | -0.076 | -0.061 | 3 | -0.008 | False |
| breakeven_trail[1R,mid] | -0.084 | -5.392 | 4769 | -0.069 | -0.073 | -0.063 | 3 | -0.015 | False |
| time_decay[0:wide,24:mid,48:tight] | -0.096 | -7.237 | 4769 | -0.076 | -0.082 | -0.070 | 3 | -0.020 | False |
| trail_only[wide] | -0.096 | -7.243 | 4769 | -0.078 | -0.084 | -0.072 | 3 | -0.018 | False |
| trail_only[mid] | -0.096 | -14.386 | 4769 | -0.091 | -0.095 | -0.088 | 3 | -0.005 | False |
