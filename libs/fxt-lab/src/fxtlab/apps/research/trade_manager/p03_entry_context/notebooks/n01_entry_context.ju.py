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
# # trade_manager/p03_entry_context · n01: does chart context at entry matter?
#
# **Where this comes from.** p01 and p02 found that how a trade is managed moves
# results by only ~0.02 R per trade, and that entry features don't tell which
# management to use. So management is frozen here at **breakeven-then-trail**, and
# the attention moves to the entries.
#
# **The question.** Do classic chart readings at the moment of entry separate the
# proposals that work from the ones that don't?
#
# - **Trend** on hourly, 4-hour and daily bars: is the trade with it or against it?
# - **Support / resistance**: how much room is there to the next zone ahead, and
#   how strong is the zone behind the trade?
#
# Two kinds of evidence: five **pre-registered hypotheses** (simple group
# comparisons), and a **walk-forward filter** that learns which proposals to skip,
# run with and without the new features.
#
# The notebook goes in order:
#
# 1. **Setup**: which p01 result, which policy.
# 2. **The context features**: what they look like, and one chart that shows them.
# 3. **Hypotheses H1–H5**.
# 4. **Buckets**: net R across the range of each feature.
# 5. **The filter**: does it pick better trades, and do the new features help?
# 6. **Conclusions** and the saved result.

# %% [markdown]
# <hr class="blue">
#
# ## 1. Setup
#
# - `BASELINE`: a p01 result that includes the frozen policy. The six development
#   pairs: `7ae4f1c9538f`. `None` = the newest lake result.
# - The hypotheses are fixed in `config.py`; don't change them because of what this
#   notebook shows (see the README's pre-registration for the 23 unseen pairs).

# %%
import polars as pl

from fxtlab.manager.features import CONTEXT_FEATURES
from fxtlake.services import get_lake
from fxtlab.apps.research.trade_manager.common import results_dir
from fxtlab.apps.research.trade_manager.p02_policy_bandit.study import latest_baseline, load_baseline
from fxtlab.apps.research.trade_manager.p03_entry_context import PROJECT
from fxtlab.apps.research.trade_manager.p03_entry_context import plots
from fxtlab.apps.research.trade_manager.p03_entry_context.config import HYPOTHESES, EntryContextConfig
from fxtlab.apps.research.trade_manager.p03_entry_context.study import build_dataset, run_context

pl.Config.set_tbl_rows(60)
pl.Config.set_tbl_cols(20)
pl.Config.set_fmt_float("mixed")

BASELINE = "7ae4f1c9538f"                       # six development pairs; None = newest lake result

baseline = BASELINE or latest_baseline()
base = load_baseline(baseline)
cfg = EntryContextConfig(baseline=baseline, policy="breakeven_trail[1R,mid]", model="gbm")
print(base.cfg.label())
cfg.label(), cfg.hash

# %%
pl.DataFrame([h.model_dump() for h in HYPOTHESES])

# %% [markdown]
# <hr class="blue">
#
# ## 2. The context features
#
# One row per proposal accepted by the policy: the old entry features, the new
# context features (all side-aligned: + means "in the trade's favour"), and the net R.
# This step resamples every pair's hourly bars to 4-hour and daily bars and finds
# swing highs and lows, so it takes a moment per pair.

# %%
ds = build_dataset(base, get_lake() if base.cfg.data == "lake" else None, cfg)
ds.rows.group_by("kind", "symbol").len().sort("kind", "symbol")

# %%
(ds.rows.filter(pl.col("kind") == "real").select(CONTEXT_FEATURES).describe()
 .filter(pl.col("statistic").is_in(["mean", "std", "min", "25%", "50%", "75%", "max"])))

# %% [markdown]
# How often the three trend readings agree, for real proposals (+1 = with the
# trade). Breakouts are with the hourly trend almost by construction; the daily
# trend is the independent one.

# %%
(ds.rows.filter(pl.col("kind") == "real").group_by("trend_1d", "trend_4h", "trend_1h").len()
 .sort("len", descending=True).head(12))

# %% [markdown]
# <hr class="blue">
#
# ## 3. Hypotheses
#
# Net R per trade in group A vs group B, the difference and its week-clustered t.
# On these six pairs H1 is a development result (it was suggested by p01); the
# confirmation run on the 23 unseen pairs is what counts.

# %%
res = run_context(ds, cfg)
res.hypotheses

# %%
plots.hypotheses(res)

# %% [markdown]
# <hr class="blue">
#
# ## 4. Buckets
#
# Net R across the range of each context feature, real vs random proposals. A
# steady slope across buckets is more convincing than one extreme bucket.

# %%
plots.buckets(res, "trend_1d")

# %%
plots.buckets(res, "ma_dist_1d")

# %%
plots.buckets(res, "room_atr")

# %%
plots.buckets(res, "back_strength")

# %%
res.buckets.filter(pl.col("kind") == "real").pivot(on="bucket", index="feature", values="net_r")

# %% [markdown]
# <hr class="blue">
#
# ## 5. The filter
#
# Walk-forward by year: the model predicts each proposal's net R from the features
# and declines the ones predicted below 0. What counts is the gap: did the accepted
# proposals do better than the declined ones? Run once with the old entry features
# and once with the context features added.

# %%
res.filter_summary()

# %%
plots.filter_gap(res)

# %%
plots.importance(res)

# %% [markdown]
# The filter's gap year by year (real proposals, entry+context):

# %%
(res.decisions.filter((pl.col("kind") == "real") & (pl.col("feature_set") == "entry+context"))
 .group_by("test_year").agg(pl.col("accept").mean().alias("accept_rate"),
                            pl.col("r").filter(pl.col("accept")).mean().alias("accepted"),
                            pl.col("r").filter(~pl.col("accept")).mean().alias("declined"))
 .with_columns((pl.col("accepted") - pl.col("declined")).alias("gap")).sort("test_year"))

# %% [markdown]
# <hr class="blue">
#
# ## 6. Conclusions

# %%
for line in res.conclusions():
    print("-", line)

# %%
out = res.save(results_dir(PROJECT))
print(out)

# %% [markdown]
# ### Reading the results
#
# 1. **Hypotheses on real proposals.** A t of 2 or more in the stated direction is
#    interesting on these pairs; only the confirmation run (t ≥ 2.6 on 23 unseen
#    pairs) makes it evidence.
# 2. **Real vs random.** An effect on both means it's about market conditions
#    (e.g. with-trend trades do better whatever the entry). Still a usable filter.
#    An effect only on real proposals is specific to breakouts.
# 3. **The filter gap**, especially entry+context vs entry: the direct measure of
#    whether the new features add anything a model can use out of sample.
# 4. **Buckets** show the shape: a steady slope suggests a real effect; a single
#    odd bucket is usually noise.
# 5. **Costs still decide.** Even a real effect of a few hundredths of an R has to
#    beat 0.03–0.08 R of costs per trade on hourly bars; that's what the 4-hour
#    Donchian runs in p01 are for.
