# manual/p05_wicktator `b13bc70e134e`

- wicktator calls, export c7f86cdeb016 (break of 5-bar extreme within 72h)
- setups 266, index calls 156 (neutral 13)
- broker `a0bb3f0ae8cd`, random seeds 49, permutations 2000

## Reading (pre-registered: D1, I1, T1)

- D1: pair setups move the called way over 120h (mean z, shuffled-sides p): +0.053, p 0.199 -> not supported
- I1: index calls move the called way over 120h (mean z, shuffled-sides p): +0.085, p 0.190 -> not supported
- T1: setups traded (break trigger, breakeven_trail[1R,mid]) beat random sides (edge in R per trade, seed p): -0.000, p 0.540 -> not supported
- index_calls 24h: 143 calls, +0.0 bp, hit rate 52%, clustered t +0.17
- index_calls 120h: 143 calls, +7.0 bp, hit rate 55%, clustered t +0.78
- pair_setups 24h: 266 calls, -2.2 bp, hit rate 50%, clustered t -0.42
- pair_setups 120h: 266 calls, +5.9 bp, hit rate 53%, clustered t +0.52
- real setups by side under breakeven_trail[1R,mid]: long -0.081 R (112), short -0.061 R (149)
- 4 of 266 setups never triggered (break); skipped pairs: none
- power: the real trades' standard error is 0.091 R, so only an edge of about 0.18 R per trade or more could show; 'not supported' is weak evidence of no edge

## Test 1: direction

| test | horizon | n | mean_bp | mean_z | hit_rate | t_cluster | p_perm |
|---|---|---|---|---|---|---|---|
| index_calls | 24 | 143 | 0.040 | 0.018 | 0.524 | 0.170 | 0.496 |
| index_calls | 120 | 143 | 7.013 | 0.085 | 0.545 | 0.783 | 0.190 |
| pair_setups | 24 | 266 | -2.170 | -0.034 | 0.496 | -0.418 | 0.280 |
| pair_setups | 120 | 266 | 5.911 | 0.053 | 0.530 | 0.525 | 0.199 |

## Test 2: real vs random sides

| policy | real_trades | real_r | real_t | random_r | random_sd | seeds | edge_r | p_seeds |
|---|---|---|---|---|---|---|---|---|
| breakeven_trail[1R,mid] | 261 | -0.070 | -0.763 | -0.069 | 0.065 | 49 | -0.000 | 0.540 |
| fixed[3R] | 261 | 0.053 | 0.326 | -0.059 | 0.091 | 49 | 0.112 | 0.140 |

## Test 2: summary

| kind | policy | trades | net_r | t_naive | hit_rate | payoff | cost_bp | hours_held |
|---|---|---|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | 12836 | -0.069 | -7.297 | 0.438 | 1.115 | 2.477 | 38.368 |
| random | fixed[3R] | 12836 | -0.058 | -3.923 | 0.243 | 2.880 | 2.235 | 101.220 |
| real | breakeven_trail[1R,mid] | 261 | -0.070 | -1.015 | 0.418 | 1.216 | 2.404 | 28.778 |
| real | fixed[3R] | 261 | 0.053 | 0.483 | 0.264 | 2.982 | 2.201 | 71.108 |

## Test 2: by side

| kind | policy | direction | trades | net_r | hit_rate |
|---|---|---|---|---|---|
| random | breakeven_trail[1R,mid] | long | 6402 | -0.039 | 0.463 |
| random | breakeven_trail[1R,mid] | short | 6434 | -0.099 | 0.414 |
| random | fixed[3R] | long | 6402 | -0.014 | 0.254 |
| random | fixed[3R] | short | 6434 | -0.103 | 0.232 |
| real | breakeven_trail[1R,mid] | long | 112 | -0.081 | 0.438 |
| real | breakeven_trail[1R,mid] | short | 149 | -0.061 | 0.403 |
| real | fixed[3R] | long | 112 | 0.067 | 0.268 |
| real | fixed[3R] | short | 149 | 0.042 | 0.262 |
