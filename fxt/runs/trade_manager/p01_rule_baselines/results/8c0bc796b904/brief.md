# trade_manager/p01_rule_baselines `8c0bc796b904`

- donchian_20_follow on AUDUSD (all years)
- source `ad2c95fc9cd8`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True}
- broker `67c192ade2d3`
- random seeds: 3

## Reading

- best policy on the real proposals: trail_only[mid] at -0.087 R per trade (5268 trades, naive t -14.20, hit rate 31%, payoff 1.37)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.029 R per trade on the real proposals, 0.023 on the random ones (policies differ in costs and holding time even without information; only a wider spread on the real proposals says management matters)
- 0 of 7 policies do better on the real proposals than on every random seed (3 seeds)
- trail_only[mid] is net positive in 0 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 15597 | -0.072 | -8.379 | 0.429 | 1.142 | 2.091 | 0.990 | 11.376 |
| random | fixed[1R,48b] | 15597 | -0.064 | -8.231 | 0.466 | 1.001 | 1.989 | 0.695 | 9.704 |
| random | fixed[2R] | 15597 | -0.085 | -8.311 | 0.336 | 1.706 | 2.048 | 1.041 | 15.911 |
| random | partial_trail[1R,mid] | 15597 | -0.070 | -8.428 | 0.455 | 1.033 | 2.088 | 1.013 | 11.810 |
| random | time_decay[0:wide,24:mid,48:tight] | 15597 | -0.068 | -9.256 | 0.352 | 1.512 | 2.133 | 0.915 | 8.888 |
| random | trail_only[mid] | 15597 | -0.063 | -15.996 | 0.328 | 1.462 | 2.104 | 0.490 | 2.831 |
| random | trail_only[wide] | 15597 | -0.067 | -9.010 | 0.351 | 1.527 | 2.130 | 0.930 | 9.175 |
| real | breakeven_trail[1R,mid] | 5268 | -0.117 | -7.985 | 0.418 | 1.082 | 2.034 | 1.002 | 10.973 |
| real | fixed[1R,48b] | 5268 | -0.100 | -7.531 | 0.450 | 0.987 | 1.921 | 0.722 | 9.414 |
| real | fixed[2R] | 5268 | -0.106 | -6.068 | 0.332 | 1.675 | 1.985 | 1.038 | 15.722 |
| real | partial_trail[1R,mid] | 5268 | -0.112 | -8.001 | 0.441 | 0.999 | 2.023 | 1.019 | 11.362 |
| real | time_decay[0:wide,24:mid,48:tight] | 5268 | -0.109 | -8.947 | 0.335 | 1.441 | 2.048 | 0.919 | 8.201 |
| real | trail_only[mid] | 5268 | -0.087 | -14.199 | 0.306 | 1.374 | 1.978 | 0.492 | 2.175 |
| real | trail_only[wide] | 5268 | -0.110 | -8.976 | 0.333 | 1.451 | 2.050 | 0.931 | 8.452 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| trail_only[mid] | -0.087 | -14.199 | 5268 | -0.063 | -0.069 | -0.058 | 3 | -0.025 | False |
| fixed[1R,48b] | -0.100 | -7.531 | 5268 | -0.063 | -0.079 | -0.048 | 3 | -0.036 | False |
| fixed[2R] | -0.106 | -6.068 | 5268 | -0.085 | -0.102 | -0.075 | 3 | -0.021 | False |
| time_decay[0:wide,24:mid,48:tight] | -0.109 | -8.947 | 5268 | -0.068 | -0.077 | -0.056 | 3 | -0.041 | False |
| trail_only[wide] | -0.110 | -8.976 | 5268 | -0.067 | -0.076 | -0.056 | 3 | -0.043 | False |
| partial_trail[1R,mid] | -0.112 | -8.001 | 5268 | -0.070 | -0.087 | -0.049 | 3 | -0.043 | False |
| breakeven_trail[1R,mid] | -0.117 | -7.985 | 5268 | -0.072 | -0.087 | -0.052 | 3 | -0.045 | False |
