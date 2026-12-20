# eurjpy_rerun

Last modified: 2026-11-28 · Version: 1.2
Purpose: rerun the earlier EURJPY baseline (CUSUM h=3 follow, triple barrier
k=1 N=48, test 2016–2023, lockbox 2024) on `fxtlab.research`, with the commands
in order and the files each one creates. v1.1: adds the notebook and the
first results. v1.2: adds the training-window trial (`gbm_rolling4y.toml`)
and its notebook (`n02`).

## Prerequisites

- EURJPY `1HOUR` and `1MIN` derived bars in the lake, each with `BarsMeta`
  and passing checks, covering 2014–2024 (2014–2015 are training only;
  2024 is the lockbox and is never read by these runs' test folds).
- Bars include bid/ask (costs are taken from the quotes).

## Commands, in order

Run from the repo root.

```bash
E=src/fxtlab/apps/research/pooled_pairs_process/eurjpy_rerun/experiments
P=pooled_pairs_process/eurjpy_rerun

# 1. the project is registered
pixi run research list

# 2. what will be built: expect "4 of 4 artifacts to build"
pixi run research experiment plan $E/take_all.toml --project $P

# 3. the control: builds events, labels, weights, features; records a run
pixi run research experiment run $E/take_all.toml --project $P

# 4. the GBM trial shares every stage: expect "0 of 4 artifacts to build"
pixi run research experiment plan $E/gbm.toml --project $P

# 5. the trial: reuses all 4 artifacts, records n_trials 1 and the DSR
pixi run research experiment run $E/gbm.toml --project $P

# 6. both runs side by side
pixi run research experiment runs --project $P

# 7. the training-window trial: the GBM with a 4-year rolling window; expect "0 of 4"
pixi run research experiment plan $E/gbm_rolling4y.toml --project $P

# 8. records a second trial (n_trials 2; the DSR deflates both GBMs' search)
pixi run research experiment run $E/gbm_rolling4y.toml --project $P
```

Run the control first: it does the expensive building (the 1MIN touch scan),
and step 4 is the check that the trial will reuse it. Do **not** pass
`--lockbox`; that spends the one look at 2024 for this strategy, ever.

## Notebooks

```bash
pixi run -e notebook marimo edit src/fxtlab/apps/research/pooled_pairs_process/eurjpy_rerun/notebooks/n01_rerun.marimo.py
pixi run -e notebook marimo edit src/fxtlab/apps/research/pooled_pairs_process/eurjpy_rerun/notebooks/n02_training_window.marimo.py
```

The same steps as the commands above, each with its values: the two specs and how they
differ, the plan, the files on disk, the recorded runs, results by year, the comparison with
the earlier run, a random-subset check of the GBM filter, and conclusions computed from the
runs. It reads the runs already recorded; the one run button records both experiments again.

`n02_training_window` asks whether the GBM's late improvement comes from its growing training
window: the two CV schemes' folds on the stored dataset, the rolling trial (its run button
records one trial), both GBMs by year, kept vs dropped events, a random-subset check, and the
verdict by the reading fixed in the spec before the run. It checks that the 2016 fold, which
is the same in both schemes, keeps the same events.

## The training-window trial

In the first GBM run the selection was inverted in 2017–2018 and worked from 2019, while the
expanding window grew from 1,719 to 5,937 training rows. `gbm_rolling4y.toml` is `gbm.toml`
with `window = { type = "rolling", years = 4 }` in `[cv]`: the 2016 fold is unchanged (the
data starts in 2012) and later folds train on ~2,400 rows. If the 2019–2023 mean kept − dropped
falls to under half the expanding GBM's, the window explains it; otherwise the test years do.

## Results (2026-11-28)

| | trades | gross bp | cost bp | net bp | positive years |
|---|---|---|---|---|---|
| control, earlier | 4,739 | +0.72 | 0.96 | −0.24 | 3 of 8 |
| control, now | 4,839 | +0.46 | 0.98 | −0.52 | 2 of 8 |
| GBM, earlier | | | | +0.94 | |
| GBM, now | 3,291 | +1.25 | 0.96 | +0.30 | 4 of 8 |

The control reproduces (trade count +2%); the GBM is weaker than before, with PSR/DSR 0.61
(one trial). Details: the project doc `2026-11-28-eurjpy-rerun-results.md`.

## Artifact keys

Keys depend on the parameters and the data *format*, not on coverage, so
they should match on any machine with the same code:

| stage             | type id                    | config         | key            |
|-------------------|----------------------------|----------------|----------------|
| events            | `sampler/cusum@1`          | `e9fc87338744` | `adb8c807c47c` |
| labels            | `labeler/triple_barrier@1` | `d05063b0b472` | `424aece501aa` |
| weights           | `weighting/uniqueness@1`   | `973118a8fb8b` | `6e5697ff80cf` |
| features.baseline | `feature_group/baseline@1` | `0832b0030262` | `04cfd0fc0f45` |

Spec hashes: `take_all.toml` `03c129372b97`, `gbm.toml` `773527b73cd2`,
`gbm_rolling4y.toml` `611c241b7927`. CV config hashes: expanding `3f07feb6c8a4` (unchanged
by the window setting), rolling 4y `f9b1f773109a`.

## Files created

Shared by the group (`runs/pooled_pairs_process/common/data/research/`):

```
.sha256-cache.db
sampler/key=adb8c807c47c/source=dukascopy/market=forex/symbol=EURJPY/year=YYYY/EURJPY-YYYY.parquet
labeler/key=424aece501aa/source=…/symbol=EURJPY/year=YYYY/EURJPY-YYYY.parquet
labeler/_cache/touches/key=a75b3a820680/source=…/symbol=EURJPY/EURJPY.parquet
weighting/key=6e5697ff80cf/source=…/symbol=EURJPY/EURJPY.parquet
feature_group/key=04cfd0fc0f45/source=…/symbol=EURJPY/year=YYYY/EURJPY-YYYY.parquet
```

One yearly file per year with bars, for the sampler, labeler and features.

The project's own (`runs/pooled_pairs_process/eurjpy_rerun/`):

```
experiments.db
artifacts/<run_id>/predictions.parquet      # one per run
```

No `runs/lockbox.db` should appear.

## Compared with the earlier results

Earlier reference: take-all 4,739 trades, +0.72 bp gross, 0.96 bp cost,
−0.24 bp net, 3 of 8 years positive; the first GBM run +0.94 bp net
(flagged as fragile). Expect close but not identical numbers, because:

- CUSUM resets at data gaps;
- the touch scan guards minute coverage and breaks same-minute ties by ticks;
- the baseline feature group has 16 bar features (no trend/flow features yet);
- the GBM has no Platt calibration;
- walk-forward purges/embargoes on the business clock, per symbol.

A trade count far from ~4.7k on the control means the events or labels
differ, and is worth checking before comparing PnL.
