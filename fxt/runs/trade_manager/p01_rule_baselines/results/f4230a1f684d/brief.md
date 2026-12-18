# trade_manager/p01_rule_baselines `f4230a1f684d`

- ma_20_50_4h_follow on EURJPY,EURUSD,GBPUSD,AUDUSD,USDJPY,EURGBP (all years)
- source `b54d07ca40bc`: {'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'interval': '4HOUR', 'trend_filter': 'none', 'trend_tf': '1DAY', 'trend_fast': 20, 'trend_slow': 50, 'kind': 'ma_cross', 'fast': 20, 'slow': 50}
- broker `66e21698008c`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at -0.022 R per trade (2013 trades, naive t -1.05, hit rate 47%, payoff 1.07)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.000 R per trade on the real proposals
- 0 of 1 policies do better on the real proposals than on every random seed (18 seeds)
- random proposals under breakeven_trail[1R,mid]: longs -0.037, shorts -0.013 R per trade (a gap between the sides is the pair's drift)
- breakeven_trail[1R,mid] is net positive in 6 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 6199 | -0.025 | -2.104 | 0.472 | 1.050 | 1.363 | 0.815 | 31.261 |
| real | breakeven_trail[1R,mid] | 2013 | -0.022 | -1.052 | 0.469 | 1.069 | 1.325 | 0.793 | 30.047 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | -0.022 | -1.052 | 2013 | -0.023 | -0.118 | 0.067 | 18 | 0.002 | False |
