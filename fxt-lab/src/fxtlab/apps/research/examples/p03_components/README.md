---
project: examples/p03_components
status: example
data: runs/examples/p03_components/
---

# examples/p03_components

**Question:** how do the `fxtlab.research` components fit together, and how do I try one?

**What it shows:** the component catalog → lake bars (same pickers as p01/p02) →
`preview()` of each built component, in pipeline order:

1. `sampler/cusum@1` → events
2. `labeler/triple_barrier@1` (+ `side_rule/follow` / `fade`) → labels
3. `weighting/uniqueness@1` → sample weights
4. `feature_group/baseline@1` → features, joined to the labels with `features_at`

then the config hashes and artifact keys the same chain would be stored under
(`plan_key`, nothing built), and how to add a component of your own.

`preview()` runs a component in memory through the same contract and
finalize step as a real build, so the tables are exactly what `build()` stores.
Nothing is written.

## Run

```bash
pixi run -e notebook marimo edit src/fxtlab/apps/research/examples/p03_components/notebooks/n01_components.marimo.py
```

Needs 1HOUR bars (and 1MIN bars for the triple barrier's touch scan; without
them the notebook scans the hourly bars instead).

## Code

- `notebooks/n01_components.marimo.py`
- library: `fxtlab.research.core` (`preview`, `plan_key`, `components`), `fxtlab.research.components`,
  `fxtlab.research.sources.LakeSource`
- shared with the other examples: `examples/common/lake.py`
