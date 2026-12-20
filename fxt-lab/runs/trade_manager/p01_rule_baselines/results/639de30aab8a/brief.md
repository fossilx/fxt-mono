# trade_manager/p01_rule_baselines `639de30aab8a`

- donchian_20_4h_follow on AUDCAD,AUDCHF,AUDJPY,AUDNZD,AUDUSD,CADCHF,CADJPY,CHFJPY,EURAUD,EURCAD,EURCHF,EURGBP,EURJPY,EURNZD,EURUSD,GBPAUD,GBPCAD,GBPCHF,GBPJPY,GBPNZD,GBPUSD,NZDCAD,NZDCHF,NZDJPY,NZDUSD,USDCAD,USDCHF,USDJPY,USDSEK (all years)
- source `7a23cd82e7e3`: {'atr_bars': 20, 'stop_atr': 2.0, 'side_rule': 'follow', 'interval': '4HOUR', 'trend_filter': 'none', 'trend_tf': '1DAY', 'trend_fast': 20, 'trend_slow': 50, 'kind': 'donchian', 'channel': 20, 'first_only': True}
- broker `ec6c6fcb4818`
- random seeds: 3

## Reading

- best policy on the real proposals: breakeven_trail[1R,mid] at -0.059 R per trade (37733 trades, naive t -10.68, hit rate 47%, payoff 1.01)
- no policy makes money on these proposals after costs
- management spread: best minus worst policy = 0.000 R per trade on the real proposals
- 0 of 1 policies do better on the real proposals than on every random seed (84 seeds)
- random proposals under breakeven_trail[1R,mid]: longs -0.036, shorts -0.054 R per trade (a gap between the sides is the pair's drift)
- held over a weekend: 35% of breakeven_trail[1R,mid] trades, +0.073 R per trade (others -0.132); worst -4.17 R. Partly selection (trades still open on Friday are the ones not stopped yet): compare the same proposals run flat by Friday
- breakeven_trail[1R,mid] is net positive in 0 of 11 years

## Summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | giveback_r | hours_held |
|---|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 113019 | -0.045 | -13.970 | 0.473 | 1.019 | 3.070 | 0.982 | 67.210 |
| real | breakeven_trail[1R,mid] | 37733 | -0.059 | -10.683 | 0.468 | 1.009 | 2.909 | 0.992 | 63.996 |

## Real vs random

| policy | real_r | real_t | real_trades | random_r | random_min | random_max | seeds | edge_r | beats |
|---|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | -0.059 | -10.683 | 37733 | -0.047 | -0.151 | 0.094 | 84 | -0.012 | False |
