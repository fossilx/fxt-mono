# ---
# jupyter:
#   jupytext:
#     formats: ipynb,.ju.py:percent
#     text_representation:
#       extension: .py
#       format_name: percent
#       format_version: '1.3'
#       jupytext_version: 1.19.7
#   kernelspec:
#     display_name: Python 3 (ipykernel)
#     language: python
#     name: python3
# ---

# %% [markdown]
# # trade_manager/p02_policy_bandit · n01: can entry conditions pick the policy?
#
# **Where this comes from.** In p01, the rule policies (fixed target, trailing
# stops, breakeven, partial close, ...) averaged about the same on Donchian
# entries, but disagreed a lot on individual trades: choosing the best policy per
# trade *in hindsight* would have added about 0.7 R per trade.
#
# **The question.** How much of that can a model get *without* hindsight? A
# contextual bandit sees what the market looked like at entry (recent returns,
# volatility, where price sits in its range, time of day, side, ...) and chooses
# one policy, or declines the trade. Walk-forward by year: every number below is
# out of sample.
#
# **Why before RL.** A full RL manager makes many decisions per trade; this makes
# one. If one well-informed choice at entry can't beat the best fixed policy, a
# per-bar agent on the same inputs is very unlikely to. If it can, the RL
# environment is worth building.
#
# The notebook goes in order:
#
# 1. **Setup**: which p01 result, which model.
# 2. **The data**: one row per proposal, its entry features and each policy's result.
# 3. **How the test works**: the four variants and how each is judged.
# 4. **Results**: summary, hindsight references, years, what the model picks, features.
# 5. **Conclusions** and the saved result.

# %% [markdown]
# <hr class="blue">
#
# ## 1. Setup
#
# - `BASELINE`: a p01 result hash; `None` = the newest one built from the lake.
#   Run p01 first: `pixi run research trade_manager p01_rule_baselines run`.
# - `model`: `"gbm"` (LightGBM, fixed parameters) or `"ridge"`.
# - `margin_r`: the decline variants skip a trade when its predicted net R is below this.
#
# Everything in `cfg` is fixed before looking at results; the four variants are
# reported together, not picked among.

# %%
import polars as pl

from fxtlab.manager.features import ENTRY_FEATURES
from fxtlake.services import get_lake
from fxtlab.apps.research.trade_manager.common import results_dir
from fxtlab.apps.research.trade_manager.p02_policy_bandit import PROJECT
from fxtlab.apps.research.trade_manager.p02_policy_bandit import plots
from fxtlab.apps.research.trade_manager.p02_policy_bandit.config import BanditConfig
from fxtlab.apps.research.trade_manager.p02_policy_bandit.study import (
    build_dataset, latest_baseline, load_baseline, run_bandit,
)

pl.Config.set_tbl_rows(40)
pl.Config.set_tbl_cols(20)
pl.Config.set_fmt_float("mixed")

BASELINE = None                                 # p01 result hash, or None for the newest lake result

baseline = BASELINE or latest_baseline()
base = load_baseline(baseline)
cfg = BanditConfig(baseline=baseline, model="gbm", margin_r=0.0)
cfg.label(), cfg.hash

# %% [markdown]
# The p01 result this learns from, and what it concluded:

# %%
print(base.cfg.label())
for line in base.conclusions():
    print("-", line)

# %% [markdown]
# <hr class="blue">
#
# ## 2. The data
#
# One row per proposal that every policy traded: the entry features (all known at
# the proposal time; signed ones multiplied by the side, so "+" means price already
# moved the trade's way) and each policy's net R. Real and random proposals are
# kept apart; each gets its own models.

# %%
ds = build_dataset(base, get_lake() if base.cfg.data == "lake" else None)
ds.rows.group_by("kind").agg(pl.len().alias("proposals"), pl.col("year").min().alias("from"),
                             pl.col("year").max().alias("to"))

# %%
(ds.rows.filter(pl.col("kind") == "real").select(ENTRY_FEATURES).describe()
 .filter(pl.col("statistic").is_in(["mean", "std", "min", "max"])))

# %% [markdown]
# Each policy's mean net R per year (real proposals): the target the models learn,
# one column per policy.

# %%
(ds.rows.filter(pl.col("kind") == "real").group_by("year").agg(pl.col(c).mean() for c in ds.r_cols)
 .sort("year"))

# %% [markdown]
# <hr class="blue">
#
# ## 3. How the test works
#
# For each test year, models are trained on the earlier years only (trades still
# open when the test year starts are dropped). One regressor per policy predicts
# that policy's net R from the entry features. Then, for every test proposal:
#
# | variant | decision | judged by |
# |---|---|---|
# | `best_fixed` | the policy that did best in the training years | the bar to beat |
# | `select` | the policy with the highest prediction | paired difference vs `best_fixed` on the same proposals |
# | `select_decline` | as `select`, but skip when the best prediction < `margin_r` | the **gap** (below) |
# | `gate` | `best_fixed`, but skip when its prediction < `margin_r` | the **gap** |
#
# **The gap.** When trades lose on average, skipping them beats `best_fixed` for
# free (no costs paid), so "beats best_fixed" means nothing for a variant that can
# skip. Instead: under `best_fixed`, did the proposals it accepted do better than
# the ones it declined? A real gap is selection skill; no gap means it just trades less.
#
# t-statistics group trades by week (trades never cross a weekend), which handles
# the overlap between trades.

# %%
res = run_bandit(ds, cfg)
res.folds

# %% [markdown]
# <hr class="blue">
#
# ## 4. Results
#
# ### Summary

# %%
res.summary()

# %% [markdown]
# ### Against the hindsight ceilings
#
# Net R per proposal over all test years. `hindsight_single_r` = the best policy of
# each test year, chosen after the fact; `oracle_r` = the best policy for every
# single trade, after the fact (the unreachable ceiling).

# %%
res.references()

# %% [markdown]
# ### Over time

# %%
plots.by_year(res)

# %%
plots.cumulative(res, "real")

# %% [markdown]
# ### Selection: accepted vs declined
#
# For the variants that can skip: `best_fixed`'s result on the proposals each one
# accepted vs declined. Bars of about the same height = no selection skill.

# %%
plots.gap(res)

# %% [markdown]
# ### What the model picks, and from what
#
# A model that always picks the same policy is just a fixed policy. One that
# switches between policies by year or by conditions is doing what a manager
# would. Then which entry features carried the most weight.

# %%
res.choices("real")

# %%
plots.choices(res, "real", "select")

# %%
plots.importance(res)

# %% [markdown]
# Longs and shorts separately (real proposals): `select` vs `best_fixed`.

# %%
(res.decisions.filter((pl.col("kind") == "real") & pl.col("variant").is_in(["best_fixed", "select"]))
 .group_by("side", "variant").agg(pl.len(), pl.col("net_r").mean()).sort("side", "variant"))

# %% [markdown]
# ### Robustness: the same test with ridge regression
#
# A linear model on the same features. If gbm finds something and ridge doesn't,
# the signal (if any) is in interactions; if neither does, it's likely not there.

# %%
res_ridge = run_bandit(ds, cfg.model_copy(update={"model": "ridge"}))
res_ridge.summary().select("kind", "variant", "accept_rate", "net_r", "diff_vs_best_fixed", "t_diff", "gap", "t_gap")

# %% [markdown]
# <hr class="blue">
#
# ## 5. Conclusions

# %%
for line in res.conclusions():
    print("-", line)

# %%
out = res.save(results_dir(PROJECT))
print(out)

# %% [markdown]
# ### Reading the results
#
# 1. **`select` vs `best_fixed` on real proposals** is the headline: one informed
#    policy choice per trade, out of sample. A paired t above 2, holding up in most
#    test years, is the case for building the RL environment.
# 2. **Real vs random.** If `select` helps on random proposals too, the useful
#    information is in the market state, not in the entries: good news for a
#    manager, since it works whatever feeds it.
# 3. **Decline variants: read the gap, not net R.** A positive gap with a decent
#    t is the first sign that some proposals can be filtered before they're managed
#    (the entry-refinement idea); no gap means skipping only saved costs.
# 4. **Choices and features.** Which policies the model switches between, and on
#    which features, says what a better entry filter or a regime switch should look at.
# 5. **Against the ceilings.** Even a clear win will be far below `oracle_r`; what
#    matters is the share of the gap between `best_fixed` and the ceiling it closes.
