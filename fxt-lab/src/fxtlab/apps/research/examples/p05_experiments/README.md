---
project: examples/p05_experiments
status: example
data: runs/examples/p05_experiments/   (artifacts in runs/examples/common/data/research/)
---

# examples/p05_experiments

**Question:** how do I declare an experiment, run it, and find it again later?

**What it shows:** two specs in `experiments/` (a GBM meta-model, and the take-all baseline as a
control) → the resolved configs → the plan (artifact keys, built or not) → a recorded run →
every run in the project, the trial count across the group, and runs compared side by side
(cumulative P&L, net bp by year, configs and artifacts each run used).

## Run

```bash
pixi run -e notebook marimo edit src/fxtlab/apps/research/examples/p05_experiments/notebooks/n01_experiments.marimo.py

# the same from the command line
pixi run research experiment plan src/fxtlab/apps/research/examples/p05_experiments/experiments/cusum_follow_gbm.toml --project examples/p05_experiments
pixi run research experiment run  src/fxtlab/apps/research/examples/p05_experiments/experiments/cusum_follow_gbm.toml --project examples/p05_experiments
pixi run research experiment runs --project examples/p05_experiments
```

Every `run` is recorded (a trial, unless the spec says `purpose = "control"`). The lockbox
(`--lockbox`, CLI only) is one look per strategy, across every project.

## Code

- `experiments/*.toml`, `notebooks/n01_experiments.marimo.py`
- library: `fxtlab.research.pipeline` (`ExperimentSpec`, `plan`, `run_experiment`, `load_run`),
  `fxtlab.research.registry`, `fxtlab.research.plots`
