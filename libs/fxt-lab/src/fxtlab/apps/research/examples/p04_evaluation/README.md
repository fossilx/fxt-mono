---
project: examples/p04_evaluation
status: example
data: runs/examples/p04_evaluation/
---

# examples/p04_evaluation

**Question:** does CUSUM + triple barrier have an edge on this pair, and does a meta-model add anything?

**What it shows** (the layout to copy for a project notebook):

1. **Target data**: pick symbol and years; price with the CUSUM events.
2. **Pipeline steps**, each previewed in memory with its plot: labels (outcomes, one event's
   barriers), weights (uniqueness), features.
3. **Dataset**: labels + weights + features + quotes, per year.
4. **Evaluation**: purged walk-forward (`cv/walk_forward@1`), three models (`take_all`, `logistic`,
   `gbm`) with their sizers, after costs (`backtest/simple@1`): folds, per-fold and overall
   metrics, cumulative P&L, net bp by year.

Everything runs in memory (`preview`, `make_dataset`, `evaluate`); nothing is stored or recorded.
Each evaluation here is still a trial: the experiment runner (component contract spec step 7) will
record them.

## Run

```bash
pixi run -e notebook marimo edit src/fxtlab/apps/research/examples/p04_evaluation/notebooks/n01_evaluation.marimo.py
```

Pick at least 3 years (walk-forward needs a training year before each test year). Uses 1MIN bars
for the touch scan when present.

## Code

- `notebooks/n01_evaluation.marimo.py`
- library: `fxtlab.research.core.preview`, `fxtlab.research.harness` (`make_dataset`, `evaluate`),
  `fxtlab.research.plots`, `fxtlab.research.components.*`
