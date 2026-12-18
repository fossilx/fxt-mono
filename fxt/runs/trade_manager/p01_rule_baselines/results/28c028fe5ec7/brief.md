# trade_manager/p01_rule_baselines `28c028fe5ec7`

- donchian_20_follow_with1day on EURJPY,EURUSD,GBPUSD,AUDUSD,USDJPY,EURGBP (all years)
- source `93d51662167b`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True, 'interval': '1HOUR', 'trend_filter': 'with', 'trend_tf': '1DAY', 'trend_fast': 20, 'trend_slow': 50}
- broker `8b49f33d6ba7`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at -0.030 R per trade (10846 trades, naive t -2.78, hit rate 44%, payoff 1.22)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.000 R per trade on the real proposals
- 0 of 1 policies do better on the real proposals than on every random seed (18 seeds)
- random proposals under breakeven_trail[1R,mid]: longs -0.038, shorts -0.026 R per trade (a gap between the sides is the pair's drift)
- breakeven_trail[1R,mid] is net positive in 3 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 32096 | -0.032 | -5.008 | 0.433 | 1.230 | 1.283 | 0.995 | 11.440 |
| real | breakeven_trail[1R,mid] | 10846 | -0.030 | -2.784 | 0.436 | 1.216 | 1.219 | 1.003 | 10.050 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | -0.030 | -2.784 | 10846 | -0.034 | -0.125 | 0.045 | 18 | 0.004 | False |
