# trade_manager/p01_rule_baselines `87734867ec27`

- donchian_20_4h_follow on AUDCAD,AUDCHF,AUDJPY,AUDNZD,AUDUSD,CADCHF,CADJPY,CHFJPY,EURAUD,EURCAD,EURCHF,EURGBP,EURJPY,EURNZD,EURUSD,GBPAUD,GBPCAD,GBPCHF,GBPJPY,GBPNZD,GBPUSD,NZDCAD,NZDCHF,NZDJPY,NZDUSD,USDCAD,USDCHF,USDJPY,USDSEK (all years)
- source `7a23cd82e7e3`: {'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'interval': '4HOUR', 'trend_filter': 'none', 'trend_tf': '1DAY', 'trend_fast': 20, 'trend_slow': 50, 'kind': 'donchian', 'channel': 20, 'first_only': True}
- broker `66e21698008c`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at -0.040 R per trade (37724 trades, naive t -8.51, hit rate 47%, payoff 1.01)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.000 R per trade on the real proposals
- 0 of 1 policies do better on the real proposals than on every random seed (84 seeds)
- random proposals under breakeven_trail[1R,mid]: longs -0.042, shorts -0.035 R per trade (a gap between the sides is the pair's drift)
- breakeven_trail[1R,mid] is net positive in 1 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 112937 | -0.038 | -13.973 | 0.468 | 1.032 | 2.814 | 0.789 | 31.237 |
| real | breakeven_trail[1R,mid] | 37724 | -0.040 | -8.506 | 0.471 | 1.014 | 2.645 | 0.792 | 29.581 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | -0.040 | -8.506 | 37724 | -0.040 | -0.117 | 0.087 | 84 | -0.001 | False |
