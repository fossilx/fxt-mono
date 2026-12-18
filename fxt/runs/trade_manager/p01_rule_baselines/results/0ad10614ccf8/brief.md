# trade_manager/p01_rule_baselines `0ad10614ccf8`

- donchian_20_follow_against1day on EURJPY,EURUSD,GBPUSD,AUDUSD,USDJPY,EURGBP (all years)
- source `14d791bb94d4`: {'channel': 20, 'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'first_only': True, 'interval': '1HOUR', 'trend_filter': 'against', 'trend_tf': '1DAY', 'trend_fast': 20, 'trend_slow': 50}
- broker `8b49f33d6ba7`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at -0.071 R per trade (9963 trades, naive t -6.45, hit rate 42%, payoff 1.19)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.000 R per trade on the real proposals
- 0 of 1 policies do better on the real proposals than on every random seed (18 seeds)
- random proposals under breakeven_trail[1R,mid]: longs -0.046, shorts -0.039 R per trade (a gap between the sides is the pair's drift)
- breakeven_trail[1R,mid] is net positive in 1 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 29310 | -0.042 | -6.552 | 0.436 | 1.183 | 1.307 | 1.002 | 11.421 |
| real | breakeven_trail[1R,mid] | 9963 | -0.071 | -6.449 | 0.420 | 1.190 | 1.227 | 1.017 | 10.098 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | -0.071 | -6.449 | 9963 | -0.041 | -0.130 | 0.003 | 18 | -0.030 | False |
