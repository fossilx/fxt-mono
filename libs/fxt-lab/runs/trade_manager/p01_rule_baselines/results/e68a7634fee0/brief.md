# trade_manager/p01_rule_baselines `e68a7634fee0`

- donchian_20_follow on AUDCAD,AUDCHF,AUDJPY,AUDNZD,CADCHF,CADJPY,CHFJPY,EURAUD,EURCAD,EURCHF,EURNZD,GBPAUD,GBPCAD,GBPCHF,GBPJPY,GBPNZD,NZDCAD,NZDCHF,NZDJPY,NZDUSD,USDCAD,USDCHF,USDSEK (all years)
- source `ae206cd7a98b`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True, 'interval': '1HOUR', 'trend_filter': 'none', 'trend_tf': '1DAY', 'trend_fast': 20, 'trend_slow': 50}
- broker `8b49f33d6ba7`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at -0.105 R per trade (115086 trades, naive t -33.27, hit rate 41%, payoff 1.14)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.000 R per trade on the real proposals
- 0 of 1 policies do better on the real proposals than on every random seed (66 seeds)
- random proposals under breakeven_trail[1R,mid]: longs -0.103, shorts -0.081 R per trade (a gap between the sides is the pair's drift)
- breakeven_trail[1R,mid] is net positive in 0 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 340525 | -0.092 | -20.306 | 0.416 | 1.158 | 3.007 | 0.998 | 12.018 |
| real | breakeven_trail[1R,mid] | 115086 | -0.105 | -33.271 | 0.413 | 1.136 | 2.855 | 0.996 | 10.579 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | -0.105 | -33.271 | 115086 | -0.089 | -0.201 | 0.368 | 66 | -0.016 | False |
