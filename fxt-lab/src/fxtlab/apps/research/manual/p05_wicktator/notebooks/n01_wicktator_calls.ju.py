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
# # manual/p05_wicktator · n01: do the channel's calls carry an edge?
#
# **Where this comes from.** The "wicktator" Telegram channel (Jul 2021 – Feb 2022)
# posted a weekly bias per currency index and long / short pair setups, each as a
# TradingView idea. The channel never kept a track record. This notebook checks
# the calls against our own data.
#
# 1. **Setup**: the export and which result to show.
# 2. **The calls**: what was extracted, per month, pair and currency.
# 3. **Test 1, direction**: did price move the called way over a day / a week?
# 4. **Test 2, trades**: setups as trades under frozen management vs random sides.
# 5. **Conclusions**: the pre-registered reading (D1, I1, T1; see README).

# %% [markdown]
# <hr class="blue">
#
# ## 1. Setup
#
# - `RESULT`: a saved result hash, or `None` for the newest lake result.
# - `RUN`: `True` runs the pre-registered study here instead (slow: every pair's minute bars).

# %%
import json

import plotly.express as px
import plotly.graph_objects as go
import polars as pl

from fxtlab.apps.research.manual.p05_wicktator import PROJECT, results_dir
from fxtlab.apps.research.manual.p05_wicktator.calls import index_calls, pair_setups
from fxtlab.apps.research.manual.p05_wicktator.export import export_hash, load_export
from fxtlab.apps.research.manual.p05_wicktator.study import WickResults

RESULT = None
RUN = False

msgs = load_export(PROJECT.paths().data.dir("export"))
setups, calls = pair_setups(msgs), index_calls(msgs)
print(f"{msgs.height} messages, export {export_hash(msgs)}: {setups.height} setups, {calls.height} index calls")

# %%
if RUN:
    from fxtlake.services import get_lake

    from fxtlab.apps.research.manual.p05_wicktator.config import WickConfig
    from fxtlab.apps.research.manual.p05_wicktator.study import run_study
    res = run_study(get_lake(), WickConfig(export_hash=export_hash(msgs)), setups, calls, progress=print)
    res.save(results_dir())
else:
    found = []
    for p in results_dir().glob("*/summary.json"):
        m = json.loads(p.read_text())
        if RESULT in (None, m["hash"]) and "SYNTHETIC" not in m["label"]:
            found.append((m["created"], p.parent))
    if not found:
        raise FileNotFoundError("no saved lake result: run `pixi run research manual p05_wicktator run` (or RUN = True)")
    res = WickResults.load(max(found)[1])
print(res.cfg.hash, res.cfg.label())

# %% [markdown]
# <hr class="blue">
#
# ## 2. The calls
#
# One row per TradingView idea, timed at the message that first linked it. Setups lean
# short (153 of 266); the most-called pairs are the yen crosses, EURUSD and GBPUSD.

# %%
by_month = setups.group_by(pl.col("time").dt.strftime("%Y-%m").alias("month"), "side").len().sort("month")
px.bar(by_month.with_columns(pl.col("side").replace_strict({1: "long", -1: "short"})), x="month", y="len",
       color="side", barmode="group", title="pair setups per month")

# %%
by_pair = setups.group_by("symbol").agg((pl.col("side") == 1).sum().alias("long"),
                                        (pl.col("side") == -1).sum().alias("short")).sort("symbol")
px.bar(by_pair.unpivot(index="symbol"), x="symbol", y="value", color="variable", title="setups per pair")

# %%
px.bar(calls.group_by("currency", "bias").len().with_columns(
    pl.col("bias").replace_strict({1: "bullish", -1: "bearish", 0: "neutral"})).sort("currency"),
    x="currency", y="len", color="bias", barmode="group", title="index calls per currency")

# %% [markdown]
# <hr class="blue">
#
# ## 3. Test 1: direction
#
# `z` = the move in the called direction, in units of the trailing hourly volatility
# × √bars. No skill: mean z ≈ 0, hit rate ≈ 50%. `p_perm`: the share of side-shuffled
# versions of the same calls that do at least as well.

# %%
res.direction()

# %%
px.histogram(res.moves, x="z", color="test", facet_col="horizon", barmode="overlay", nbins=40,
             title="signed move per call (z)")

# %% [markdown]
# Index calls per currency: is any one currency carrying the result?

# %%
(res.moves.filter(pl.col("test") == "index_calls")
 .group_by("key", "horizon").agg(pl.len().alias("n"), pl.col("z").mean().alias("mean_z"),
                                 (pl.col("ret_bp") > 0).mean().alias("hit_rate"))
 .sort("horizon", "key"))

# %% [markdown]
# <hr class="blue">
#
# ## 4. Test 2: trades vs random sides
#
# Each setup: wait for a break in its direction, stop at the 24-bar swing, manage under
# frozen rules. The control runs the same setups with a random side, 49 times. The
# real result should sit to the right of the random seeds.

# %%
res.vs_random()

# %%
acc = res.episodes.filter(pl.col("accepted"))
seed_means = acc.filter(pl.col("kind") == "random").group_by("policy", "source_id").agg(pl.col("net_r").mean())
real_means = acc.filter(pl.col("kind") == "real").group_by("policy").agg(pl.col("net_r").mean())
fig = px.histogram(seed_means, x="net_r", facet_col="policy", nbins=20, title="random-side seeds (net R per trade) vs real")
for k, (pol, r) in enumerate(real_means.sort("policy").iter_rows()):
    fig.add_vline(x=r, line_color="red", col=k + 1)
fig

# %%
res.by_side()

# %%
res.trades()

# %% [markdown]
# <hr class="blue">
#
# ## 5. Conclusions
#
# D1, I1 and T1 were fixed before the first run (README). Everything else is description.

# %%
for line in res.conclusions():
    print("-", line)
