# trade_manager/p01_rule_baselines `8c7b073757f1`

- rsi_14_30_70_follow on EURJPY,EURUSD,GBPUSD,AUDUSD,USDJPY,EURGBP (all years)
- source `3f007fdcaccc`: {'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'interval': '1HOUR', 'trend_filter': 'none', 'trend_tf': '1DAY', 'trend_fast': 20, 'trend_slow': 50, 'kind': 'rsi_revert', 'n': 14, 'low': 30.0, 'high': 70.0}
- broker `abe3346a833a`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at -0.064 R per trade (12915 trades, naive t -6.74, hit rate 43%, payoff 1.15)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.000 R per trade on the real proposals
- 0 of 1 policies do better on the real proposals than on every random seed (18 seeds)
- random proposals under breakeven_trail[1R,mid]: longs -0.042, shorts -0.028 R per trade (a gap between the sides is the pair's drift)
- breakeven_trail[1R,mid] is net positive in 0 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 38725 | -0.035 | -6.204 | 0.433 | 1.218 | 1.295 | 0.999 | 11.354 |
| real | breakeven_trail[1R,mid] | 12915 | -0.064 | -6.739 | 0.432 | 1.149 | 1.261 | 0.992 | 11.799 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | -0.064 | -6.739 | 12915 | -0.036 | -0.083 | 0.054 | 18 | -0.029 | False |
