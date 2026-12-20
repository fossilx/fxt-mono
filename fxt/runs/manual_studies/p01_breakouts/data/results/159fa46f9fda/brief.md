# manual_studies/p01_breakouts · 159fa46f9fda

_created 2026-12-01T22:10:55+00:00_

## Config

```json
{
 "symbols": [
  "GBPJPY"
 ],
 "cross_symbols": [
  "EURJPY",
  "USDJPY"
 ],
 "years": [],
 "interval": "1MIN",
 "source": "dukascopy",
 "market": "forex",
 "open": "london",
 "weekdays": [
  0,
  1,
  2,
  3,
  4
 ],
 "pre_windows": [
  30,
  60,
  120
 ],
 "box_minutes": 60,
 "atr_days": 14,
 "min_coverage": 0.8,
 "horizons": [
  5,
  15,
  30,
  60,
  120,
  240
 ],
 "hit_pips": [
  10.0,
  20.0,
  30.0,
  50.0
 ],
 "keep_paths": true,
 "str_bins": 3,
 "holdout_from": null,
 "n_shuffles": 200,
 "fdr": 0.1,
 "spread": "bar",
 "model_horizon": 60,
 "seed": 0
}
```

## Summary

- **label**: GBPJPY @ london (08:00 Europe/London)
- **open_utc_examples**: {'2024-01-15': '08:00 UTC', '2024-07-15': '07:00 UTC'}
- **events**: 3099
- **events_per_symbol**: {'GBPJPY': 3099}
- **years**: 2013-2024
- **holdout_from**: 2021
- **dropped**: {'GBPJPY': {'no_t0_bar': 20, 'no_atr': 14, 'pre_coverage': 0, 'post_coverage': 0}}
- **median_spread_pips**: 1.543
- **median_atr_pips**: 142
- **n_tests**: 109
- **fdr**: 0.1
- **verdicts**: {'not significant': 109}
- **confirmed**: []
- **model_auc**: {'GBPJPY own train': 0.5017, 'GBPJPY own test': 0.4911, 'GBPJPY own+cross train': 0.4968, 'GBPJPY own+cross test': 0.5133}
- **largest_follow_gross_train**: GBPJPY pre120 str=1 h60: +0.18 pips/trade net (gross +1.74, n 686)
- **box**: {'GBPJPY train': 'break 100%, follow 52%, net -0.50 pips', 'GBPJPY test': 'break 99%, follow 50%, net -0.75 pips'}

## tests

| symbol | family | label | n_train | effect_train | q_train | effect_test | p_test | years_same_sign | verdict | covers_spread |
|---|---|---|---|---|---|---|---|---|---|---|
| GBPJPY | persistence | rho(pre60 ret, fwd15) | 2060 | 0.06963 | 0.5423 | 0.06209 | 0.04478 | 0.875 | not significant | — |
| GBPJPY | continuation | P(fwd120 same sign as pre30), str=1 | 685 | -0.04606 | 0.5423 | -0.02742 | 0.3582 | 0.875 | not significant | — |
| GBPJPY | persistence | rho(pre120 ret, fwd15) | 2060 | 0.0604 | 0.5423 | 0.06769 | 0.04478 | 0.75 | not significant | — |
| GBPJPY | first_hit | P(first 10-pip touch in pre60 direction) | 2052 | 0.02578 | 0.5875 | 0.04788 | 0.00995 | 0.875 | not significant | — |
| GBPJPY | persistence | rho(pre60 ret, fwd30) | 2060 | 0.04445 | 0.5875 | 0.04557 | 0.1791 | 0.75 | not significant | — |
| GBPJPY | persistence | rho(pre60 ret, fwd5) | 2060 | 0.04375 | 0.5875 | 0.09325 | 0.004975 | 0.625 | not significant | — |
| GBPJPY | continuation | P(fwd15 same sign as pre60), str=all | 2051 | 0.0225 | 0.5875 | 0.02337 | 0.1343 | 0.625 | not significant | — |
| GBPJPY | continuation | P(fwd15 same sign as pre30), str=1 | 685 | -0.03677 | 0.5875 | -0.009214 | 0.806 | 0.625 | not significant | — |
| GBPJPY | box_break | rho(break agrees with pre120, pips after the break) | 2050 | -0.041 | 0.5875 | -0.004642 | 0.8706 | 0.75 | not significant | — |
| GBPJPY | continuation | P(fwd5 same sign as pre60), str=all | 2049 | 0.02232 | 0.5875 | 0.03491 | 0.02985 | 0.75 | not significant | — |
| GBPJPY | continuation | P(fwd15 same sign as pre60), str=1 | 681 | 0.03668 | 0.5875 | 0.02641 | 0.3532 | 0.75 | not significant | — |
| GBPJPY | continuation | P(fwd120 same sign as pre120), str=3 | 686 | -0.03278 | 0.5875 | 0.02805 | 0.3532 | 0.75 | not significant | — |
| GBPJPY | persistence | rho(pre120 ret, fwd5) | 2060 | 0.04055 | 0.6101 | 0.08819 | 0.004975 | 0.5 | not significant | — |
| GBPJPY | continuation | P(fwd5 same sign as pre30), str=2 | 684 | -0.0348 | 0.6101 | 0.02234 | 0.398 | 0.75 | not significant | — |
| GBPJPY | continuation | P(fwd15 same sign as pre120), str=3 | 687 | 0.03233 | 0.6101 | -0.005172 | 0.8955 | 0.625 | not significant | — |

_94 more rows not shown_

## box

| symbol | split | box_size | n_days | p_break | p_break_lo | p_break_hi | p_up_first | median_box_pips | median_brk_min | p_follow | mean_follow_pips | mean_net_pips | median_mfe_pips | median_mae_pips |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GBPJPY | train | all | 2060 | 0.9956 | 0.9917 | 0.9977 | 0.4744 | 28.8 | 6 | 0.5202 | 1.038 | -0.5021 | 29.35 | -24.55 |
| GBPJPY | train | small | 699 | 1 | 0.9945 | 1 | 0.4793 | 20.1 | 5 | 0.5179 | 0.6574 | -0.9038 | 27.4 | -23.25 |
| GBPJPY | train | mid | 711 | 1 | 0.9946 | 1 | 0.4529 | 28.3 | 6 | 0.5316 | 1.574 | 0.06865 | 30.25 | -23.95 |
| GBPJPY | train | large | 650 | 0.9862 | 0.9739 | 0.9927 | 0.493 | 45.1 | 13 | 0.5101 | 0.8587 | -0.6971 | 29.8 | -27.5 |
| GBPJPY | test | all | 1039 | 0.9865 | 0.9775 | 0.992 | 0.5424 | 30.45 | 4 | 0.5044 | 1.235 | -0.7523 | 27.7 | -24.75 |
| GBPJPY | test | small | 334 | 1 | 0.9886 | 1 | 0.5599 | 20.5 | 4 | 0.5359 | 3.358 | 1.266 | 28.53 | -21.4 |
| GBPJPY | test | mid | 322 | 0.9907 | 0.973 | 0.9968 | 0.5392 | 29.08 | 4 | 0.4828 | 0.7492 | -1.144 | 23.95 | -24.8 |
| GBPJPY | test | large | 383 | 0.9713 | 0.9493 | 0.9839 | 0.5296 | 46.35 | 6 | 0.4946 | -0.255 | -2.228 | 29.65 | -26.8 |

## model_summary

| symbol | features | split | n | auc | null_mean | null_p95 | p |
|---|---|---|---|---|---|---|---|
| GBPJPY | own | train | 1556 | 0.5017 | 0.4949 | 0.5196 | 0.9524 |
| GBPJPY | own | test | 1039 | 0.4911 | 0.4959 | 0.5323 | 0.7619 |
| GBPJPY | own+cross | train | 1556 | 0.4968 | 0.4975 | 0.5336 | 0.9048 |
| GBPJPY | own+cross | test | 1039 | 0.5133 | 0.4989 | 0.5287 | 0.5238 |
