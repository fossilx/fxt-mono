---
title: EURJPY Rerun on fxtlab.research — Results
purpose: Read-out of the EURJPY baseline (ML pipeline spec v3 §9.5) rerun on the new fxtlab.research system — does the new system reproduce the earlier numbers, and does the GBM result hold up? Also records the training-window trial and its reading, fixed before it runs.
version: 1.2
last_modified: 2026-11-28
status: active — v1.1 results final; training-window trial (`gbm_rolling4y.toml`) specified, not yet run
related: 2026-11-09-ml-pipeline-spec-v3.md §9.5, claude/2026-11-28-component-contract-spec.md §14, §17, claude/2026-11-23-jpy-cross-test-results.md, project pooled_pairs_process/eurjpy_rerun (README, notebooks n01_rerun, n02_training_window)
---

# EURJPY Rerun on fxtlab.research — Results

## Revision log

| version | date | summary |
|---|---|---|
| 1.0 | 2026-11-28 | Control and GBM runs, comparison with the earlier run, reading. |
| 1.1 | 2026-11-28 | Random-subset check and kept-vs-dropped by year (notebook §8); GBM not distinguishable from random filtering; selection inverted in 2017–2018. |
| 1.2 | 2026-11-28 | Training-window trial specified: `gbm_rolling4y.toml` (4-year rolling window, `cv/walk_forward` `window` setting), its reading fixed before the run, notebook n02. No new results yet. |

## Setup

- Project `pooled_pairs_process/eurjpy_rerun`; specs `take_all.toml` (control, spec `03c129372b97`) and `gbm.toml` (trial, spec `773527b73cd2`).
- CUSUM h=3, vol_span=120, vol_warmup=48, follow; triple barrier k=1, 48-bar vertical, 1MIN scan; uniqueness weights; 16 baseline bar features; walk-forward test years 2016–2023, lockbox 2024 (not touched); simple backtest, slippage 0.2 pip per side.
- Artifact keys (shared by the group): events `adb8c807c47c`, labels `424aece501aa`, weights `6e5697ff80cf`, features `04cfd0fc0f45`.
- Runs (2026-11-28 evening ET): control `20261129T035434-d7ca3b` (built 4), repeat control `20261129T035514-876469` (reused 4, identical numbers), GBM `20261129T035526-3d8070` (reused 4).

## Results by test year (net bp per trade)

| year | control trades | control net | GBM trades | GBM net | GBM AUC |
|---|---|---|---|---|---|
| 2016 | 582 | −1.59 | 294 | −1.42 | 0.538 |
| 2017 | 588 | −1.50 | 217 | −3.07 | 0.542 |
| 2018 | 625 | −2.98 | 355 | −4.44 | 0.589 |
| 2019 | 559 | −0.20 | 463 | **+1.81** | 0.634 |
| 2020 | 625 | **+0.61** | 464 | **+3.04** | 0.563 |
| 2021 | 625 | −0.69 | 570 | −0.75 | 0.484 |
| 2022 | 615 | **+2.48** | 393 | **+3.86** | 0.551 |
| 2023 | 620 | −0.34 | 535 | **+0.55** | 0.578 |
| **all** | **4,839** | **−0.52** | **3,291** | **+0.30** | **0.560** |

## Against the earlier run

| | earlier | now |
|---|---|---|
| control trades | 4,739 | 4,839 (+2.1%) |
| control gross / cost / net bp | +0.72 / 0.96 / −0.24 | +0.46 / 0.98 / −0.52 |
| control positive years | 3 of 8 | 2 of 8 |
| GBM net bp | +0.94 | +0.30 |
| GBM PSR / DSR | — | 0.61 / 0.61 (n_trials 1) |

Known differences in the new system: CUSUM resets at data gaps; the minute scan guards coverage and breaks same-minute ties by ticks; baseline features only (no trend/flow); no Platt calibration on the GBM; purge/embargo on the business clock.

## Random-subset check (notebook §8)

Random subsets of the control's events, the same size as the GBM's kept set in each test year, using the control's per-event net (all costs included); 2,000 draws, seed 20261128. Records nothing.

- GBM **+0.30 bp**; random subsets mean −0.41 bp (5–95%: −1.45 to +0.58).
- **12.6%** of random subsets do at least as well → not distinguishable from random filtering at 5%.

**Kept vs dropped, net bp per event, by year:**

| year | dropped | kept | net dropped | net kept | kept − dropped |
|---|---|---|---|---|---|
| 2016 | 288 | 294 | −1.77 | −1.42 | +0.35 |
| 2017 | 371 | 217 | −0.59 | −3.07 | **−2.48** |
| 2018 | 270 | 355 | −1.05 | −4.44 | **−3.40** |
| 2019 | 96 | 463 | −9.90 | +1.81 | +11.72 |
| 2020 | 161 | 464 | −6.40 | +3.04 | +9.44 |
| 2021 | 55 | 570 | −0.08 | −0.75 | −0.67 |
| 2022 | 222 | 393 | +0.05 | +3.86 | +3.81 |
| 2023 | 85 | 535 | −5.92 | +0.55 | +6.47 |

## Reading

- **Reproduction holds.** Trade count within 2% and an essentially unchanged cost per trade mean events and labels agree with the old pipeline. The new system can stand in for v1 on this baseline.
- **Control: no edge after costs.** A small gross tilt (+0.46 bp) is more than consumed by ~1 bp of cost; 2 of 8 years net positive. Same conclusion as before.
- **GBM: not better than chance.** Net +0.30 bp vs +0.94 before, and 12.6% of random same-size subsets match it. PSR 0.61 is far from 0.95.
- **The selection is inverted early and works late.** In 2017–2018 the kept events lose 2.5–3.4 bp more than the dropped ones; in 2019, 2020, 2022 and 2023 the model drops a small, clearly bad set (−6 to −10 bp in 2019, 2020, 2023) and the kept events are better by 4–12 bp. The keep rate also shifts: ~50% in 2016–2018, 75–91% from 2019.
- **Hypothesis (untested):** the late improvement comes from the expanding training window (more years of training data per fold) rather than a regime change. A fixed-length rolling window would separate the two.
- **The DSR understates the search.** n_trials is 1 because the new registry starts empty; the real history includes earlier GBM and filter variants on this pair, so the true deflation would be harsher.
- **Lower result may be features/calibration.** The trend/flow features and Platt calibration are not ported yet; the gap to +0.94 bp can't be attributed until they are.

## Training-window trial (specified 2026-11-28, not yet run)

**Question.** Does the GBM's late improvement come from the expanding window (the 2019–2023 folds trained on 3,514–5,937 rows, the 2017–2018 folds on 2,298 and 2,888) or from the test years themselves?

**Trial.** `gbm_rolling4y.toml` (spec `611c241b7927`, strategy `cusum_h3_follow`): `gbm.toml` with `window = { type = "rolling", years = 4 }` in `[cv]` (cv config `f9b1f773109a`; the expanding cv's hash `3f07feb6c8a4` is unchanged). Every stage is reused (plan: 0 of 4 to build). It counts as a trial: n_trials becomes 2 in the group.

**Why 4 years.** EURJPY data starts in February 2012, so the expanding run's 2016 fold already trained on 2012–2015 (1,719 rows). With 4 years:
- the 2016 fold is the same in both runs, so the two GBMs must keep exactly the same 2016 events (a correctness check, reported in n02 §2 and §6);
- every later fold trains on ~2,400 rows (4 × ~600 per year), about what the inverted 2017–2018 folds had.

**Reading, fixed before the run** (n02 §8 computes it):

| 2019–2023 mean kept − dropped, rolling GBM | conclusion |
|---|---|
| under half the expanding GBM's (+6.15 bp, the mean of the table above over 2019–2023) | the late improvement comes from the training window |
| half or more | it comes from the test years (a regime), not the window |

Also reported: net bp and AUC by year, the random-subset check for the rolling GBM, PSR/DSR with n_trials 2.

**Limits.** A rolling window changes two things at once: how much training data a fold has and how old the oldest of it is. A "window" result doesn't say which; telling them apart would take another trial (e.g. a longer rolling window, or the expanding window with older rows down-weighted). One trial, one pair: whichever way it reads, the GBM stays a candidate filter, not a strategy, until it beats random subsets.

## Next

- Run `gbm_rolling4y.toml` (README step 8) and read it in notebook n02; record the results here (v1.3).
- Port trend/flow features (second feature group) and calibration, then rerun the GBM as a new trial.
- Lockbox stays closed.
