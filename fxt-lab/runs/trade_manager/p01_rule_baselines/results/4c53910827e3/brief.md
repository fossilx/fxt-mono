# trade_manager/p01_rule_baselines `4c53910827e3`

- donchian_20_4h_follow on EURJPY,EURUSD,GBPUSD,AUDUSD,USDJPY,EURGBP (all years)
- source `c9c0552271d2`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True, 'interval': '4HOUR', 'trend_filter': 'none', 'trend_tf': '1DAY', 'trend_fast': 20, 'trend_slow': 50}
- broker `69339f5c167f`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at -0.017 R per trade (8011 trades, naive t -1.63, hit rate 48%, payoff 1.04)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.000 R per trade on the real proposals
- 0 of 1 policies do better on the real proposals than on every random seed (15 seeds)
- random proposals under breakeven_trail[1R,mid]: longs -0.021, shorts -0.001 R per trade (a gap between the sides is the pair's drift)
- breakeven_trail[1R,mid] is net positive in 4 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 23952 | -0.011 | -1.786 | 0.475 | 1.075 | 1.368 | 0.802 | 30.558 |
| real | breakeven_trail[1R,mid] | 8011 | -0.017 | -1.632 | 0.479 | 1.043 | 1.282 | 0.798 | 29.192 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | -0.017 | -1.632 | 8011 | -0.011 | -0.068 | 0.087 | 15 | -0.006 | False |
