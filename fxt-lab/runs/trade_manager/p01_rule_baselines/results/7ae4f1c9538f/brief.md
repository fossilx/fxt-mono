# trade_manager/p01_rule_baselines `7ae4f1c9538f`

- donchian_20_follow on EURJPY,EURUSD,GBPUSD,AUDUSD,USDJPY,EURGBP (all years)
- source `ad2c95fc9cd8`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True}
- broker `67c192ade2d3`
- random seeds: 3

## Reading

- best policy on the real proposals: fixed[2R] at -0.036 R per trade (29959 trades, naive t -4.79, hit rate 35%, payoff 1.72)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.026 R per trade on the real proposals, 0.017 on the random ones (policies differ in costs and holding time even without information; only a wider spread on the real proposals says management matters)
- 0 of 7 policies do better on the real proposals than on every random seed (18 seeds)
- fixed[2R] is net positive in 1 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 88631 | -0.038 | -10.228 | 0.433 | 1.208 | 1.299 | 0.997 | 11.427 |
| random | fixed[1R,48b] | 88631 | -0.046 | -14.239 | 0.477 | 0.996 | 1.213 | 0.688 | 9.779 |
| random | fixed[2R] | 88631 | -0.045 | -10.359 | 0.351 | 1.712 | 1.260 | 1.024 | 16.039 |
| random | partial_trail[1R,mid] | 88631 | -0.039 | -10.945 | 0.466 | 1.058 | 1.294 | 1.031 | 11.894 |
| random | time_decay[0:wide,24:mid,48:tight] | 88631 | -0.035 | -10.805 | 0.363 | 1.595 | 1.313 | 0.920 | 9.072 |
| random | trail_only[mid] | 88631 | -0.051 | -30.501 | 0.334 | 1.516 | 1.309 | 0.492 | 3.149 |
| random | trail_only[wide] | 88631 | -0.034 | -10.342 | 0.361 | 1.614 | 1.312 | 0.937 | 9.396 |
| real | breakeven_trail[1R,mid] | 29959 | -0.043 | -6.688 | 0.429 | 1.217 | 1.232 | 1.005 | 10.140 |
| real | fixed[1R,48b] | 29959 | -0.042 | -7.504 | 0.479 | 0.995 | 1.137 | 0.684 | 8.592 |
| real | fixed[2R] | 29959 | -0.036 | -4.790 | 0.353 | 1.724 | 1.190 | 1.020 | 14.636 |
| real | partial_trail[1R,mid] | 29959 | -0.042 | -6.969 | 0.466 | 1.049 | 1.228 | 1.038 | 10.612 |
| real | time_decay[0:wide,24:mid,48:tight] | 29959 | -0.049 | -8.865 | 0.358 | 1.569 | 1.244 | 0.932 | 7.619 |
| real | trail_only[mid] | 29959 | -0.062 | -22.215 | 0.326 | 1.471 | 1.199 | 0.495 | 2.054 |
| real | trail_only[wide] | 29959 | -0.048 | -8.679 | 0.357 | 1.579 | 1.244 | 0.942 | 7.813 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| fixed[2R] | -0.036 | -4.790 | 29959 | -0.045 | -0.102 | 0.017 | 18 | 0.009 | False |
| fixed[1R,48b] | -0.042 | -7.504 | 29959 | -0.046 | -0.079 | -0.017 | 18 | 0.004 | False |
| partial_trail[1R,mid] | -0.042 | -6.969 | 29959 | -0.039 | -0.087 | 0.008 | 18 | -0.003 | False |
| breakeven_trail[1R,mid] | -0.043 | -6.688 | 29959 | -0.038 | -0.087 | 0.016 | 18 | -0.005 | False |
| trail_only[wide] | -0.048 | -8.679 | 29959 | -0.034 | -0.084 | 0.027 | 18 | -0.014 | False |
| time_decay[0:wide,24:mid,48:tight] | -0.049 | -8.865 | 29959 | -0.035 | -0.082 | 0.022 | 18 | -0.014 | False |
| trail_only[mid] | -0.062 | -22.215 | 29959 | -0.051 | -0.095 | -0.017 | 18 | -0.011 | False |
