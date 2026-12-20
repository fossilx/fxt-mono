# manual_studies/p01_breakouts/scan · 84b3f164572e

_created 2026-12-02T02:38:07+00:00_

## Config

```json
{
 "symbols": [
  "GBPJPY"
 ],
 "years": [],
 "interval": "1MIN",
 "source": "dukascopy",
 "market": "forex",
 "tz": "Europe/London",
 "step": 15,
 "first_slot": "00:00",
 "last_slot": "23:59",
 "weekdays": [
  0,
  1,
  2,
  3,
  4
 ],
 "by_weekday": true,
 "pre_minutes": 60,
 "post_minutes": 60,
 "big_pips": 30.0,
 "atr_days": 14,
 "min_coverage": 0.8,
 "holdout_from": null,
 "fdr": 0.05,
 "min_n": 100,
 "seed": 0
}
```

## Summary

- **label**: GBPJPY · every 15 min (Europe/London) · pre 60 / post 60 min
- **rows (day x slot)**: 290350
- **days per symbol**: {'GBPJPY': 3114}
- **years**: 2013-2024
- **holdout_from**: 2021
- **slots**: 96
- **tests (with enough days)**: 1695
- **fdr**: 0.05
- **verdicts**: {'holds direction': 9, 'confirmed': 17, 'fails holdout': 3, 'not significant': 1666}
- **placebo passes (continuation)**: 0
- **real passes (continuation)**: 19
- **most active slots (median post range / ATR)**: ['GBPJPY 15:00: 0.27 ATR (39 pips)', 'GBPJPY 14:30: 0.25 ATR (37 pips)', 'GBPJPY 15:15: 0.25 ATR (36 pips)', 'GBPJPY 14:45: 0.25 ATR (36 pips)', 'GBPJPY 08:00: 0.25 ATR (36 pips)']
- **most consistent**: ['GBPJPY continuation 22:15 all: -0.0747 (holdout -0.0593, q 1.4e-06, years 100%)', 'GBPJPY continuation 21:00 all: -0.047 (holdout -0.035, q 0.0051, years 100%)', 'GBPJPY box_break 09:30 all: +2.57 (holdout +2.89, q 0.0054, years 100%)', 'GBPJPY continuation 03:45 all: -0.045 (holdout -0.0305, q 0.0063, years 100%)', 'GBPJPY continuation 22:00 Wed: -0.1 (holdout -0.0763, q 0.0063, years 100%)', 'GBPJPY box_break 22:15 all: -1.58 (holdout -1.42, q 0.0081, years 100%)', 'GBPJPY continuation 22:00 all: -0.0814 (holdout -0.0859, q 9.4e-08, years 88%)', 'GBPJPY continuation 04:00 all: -0.0519 (holdout -0.0275, q 0.00088, years 88%)', 'GBPJPY continuation 22:30 all: -0.0582 (holdout -0.0733, q 0.00088, years 88%)', 'GBPJPY continuation 22:45 all: -0.0577 (holdout -0.0316, q 0.00093, years 88%)']

## tests

| symbol | family | slot_label | weekday | n_train | effect_train | q_train | effect_test | p_test | years_same_sign | covers_spread | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| GBPJPY | continuation | 22:00 | all | 1623 | -0.08137 | 9.362e-08 | -0.08588 | 1.099e-06 | 0.875 | False | confirmed |
| GBPJPY | continuation | 22:15 | all | 1631 | -0.07467 | 1.382e-06 | -0.05931 | 0.0006927 | 1 | False | confirmed |
| GBPJPY | box_break | 22:15 | Thu | 324 | -3.105 | 0.0003324 | -0.8853 | 0.3311 | 1 | False | holds direction |
| GBPJPY | continuation | 04:00 | all | 2058 | -0.05186 | 0.0008799 | -0.02746 | 0.07696 | 0.875 | False | confirmed |
| GBPJPY | continuation | 22:30 | all | 1631 | -0.05819 | 0.0008799 | -0.07331 | 3.075e-05 | 0.875 | False | confirmed |
| GBPJPY | continuation | 22:45 | all | 1628 | -0.05766 | 0.0009255 | -0.03159 | 0.07247 | 0.875 | False | confirmed |
| GBPJPY | drift | 21:00 | all | 2027 | 1.201 | 0.005099 | 1.638 | 0.0003385 | 0.875 | False | confirmed |
| GBPJPY | continuation | 21:00 | all | 2019 | -0.047 | 0.005099 | -0.03497 | 0.02555 | 1 | False | confirmed |
| GBPJPY | box_break | 09:30 | all | 1733 | 2.574 | 0.005388 | 2.887 | 6.025e-05 | 1 | True | confirmed |
| GBPJPY | continuation | 21:30 | all | 1629 | -0.05098 | 0.006291 | -0.01855 | 0.2913 | 1 | False | holds direction |
| GBPJPY | continuation | 03:45 | all | 2055 | -0.04496 | 0.006291 | -0.03048 | 0.04974 | 1 | False | confirmed |
| GBPJPY | continuation | 22:00 | Wed | 406 | -0.1004 | 0.006291 | -0.07634 | 0.02947 | 1 | False | confirmed |
| GBPJPY | continuation | 04:45 | all | 2052 | -0.04454 | 0.006291 | -0.02686 | 0.08456 | 0.875 | False | confirmed |
| GBPJPY | continuation | 22:00 | Mon | 405 | -0.1001 | 0.006291 | -0.1442 | 4.938e-05 | 0.875 | False | confirmed |
| GBPJPY | continuation | 23:00 | Thu | 409 | -0.0996 | 0.006291 | -0.02475 | 0.4817 | 1 | False | holds direction |

_1680 more rows not shown_
