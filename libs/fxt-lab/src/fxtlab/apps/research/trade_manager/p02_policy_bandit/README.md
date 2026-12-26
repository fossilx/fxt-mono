---
project: trade_manager/p02_policy_bandit
status: started
results: runs/trade_manager/p02_policy_bandit/results/<config-hash>/   (committable; outside data/)
input: a saved p01_rule_baselines result
---

# trade_manager/p02_policy_bandit

**Question:** can the conditions at entry tell which management policy will work for a trade?

p01 (EURJPY Donchian, 2013–2023) found the rule policies average within a few hundredths of an R
of each other, but disagree a lot per trade: picking the best policy per trade in hindsight would
add about 0.7 R. This project measures how much of that a model can capture out of sample, with
one choice per trade (a contextual bandit). It's the cheap test before a per-bar RL manager: if one
informed choice at entry can't beat the best fixed policy, an agent on the same inputs is unlikely to.

**Design:**

- **Input:** a saved p01 result: every proposal (real and random) with every policy's net R.
- **Features** (`fxtlab.manager.features`): returns over 1/4/24/120 hours (vol-scaled), volatility and
  ATR ratios, ATR in bp, position in the 24/120-hour range, 24-hour trend efficiency, spread ratio,
  hour, weekday, side, minutes to the weekend. Signed features are multiplied by the side.
- **Model:** one regressor per policy (LightGBM with fixed parameters, or ridge), net R as target.
- **Variants** (fixed in advance, all reported): `best_fixed`, `select`, `select_decline`, `gate`.
- **Walk-forward:** test each year once there are 3 training years before it; trades still open at
  the start of the test year are dropped from training. Real and random proposals get separate models.
- **Judging:** `select` by its paired difference vs `best_fixed`; the decline variants by the
  accepted-vs-declined gap under `best_fixed` (skipping losing trades beats any policy for free, so
  their raw net R says nothing). t-statistics group trades by week.

## Code

```python
from fxtlake.services import get_lake
from fxtlab.apps.research.trade_manager.common import results_dir
from fxtlab.apps.research.trade_manager.p02_policy_bandit import PROJECT
from fxtlab.apps.research.trade_manager.p02_policy_bandit.config import BanditConfig
from fxtlab.apps.research.trade_manager.p02_policy_bandit.study import build_dataset, latest_baseline, load_baseline, run_bandit

base = load_baseline(latest_baseline())
ds   = build_dataset(base, get_lake())
res  = run_bandit(ds, BanditConfig(baseline=base.cfg.hash))
res.summary(); res.references(); res.by_year("real"); res.choices("real"); res.importance
print("\n".join(res.conclusions()))
res.save(results_dir(PROJECT))
```

```bash
pixi run research trade_manager p01_rule_baselines run -s EURJPY       # the input
pixi run research trade_manager p02_policy_bandit run                  # newest lake p01 result, gbm
pixi run research trade_manager p02_policy_bandit run --model ridge
pixi run research trade_manager p02_policy_bandit show
```

Notebook: `notebooks/n01_policy_bandit.ju.py` (jupytext percent; open with **Open With → Jupytext
Notebook** in `pixi run lab`).

## Watch out for

- **Small data.** About 450 real proposals a year on one pair; eight test years. More pairs in the
  p01 run give the models more to learn from.
- **The fixed bar moves.** `best_fixed` is re-chosen each year from the training years, so it can
  switch policies; that's the honest baseline (the best policy in hindsight is reported separately).
- **One choice per trade.** The bandit commits at entry; a per-bar manager could react later. A null
  result here is strong evidence against the inputs, not against per-bar management with better inputs.

## Log

- 2026-12-07: created; dataset (entry features + p01 net R), walk-forward bandit, gap test, CLI, n01 notebook.
  Verified on a random walk (no variant shows skill) and on a planted signal (found).
