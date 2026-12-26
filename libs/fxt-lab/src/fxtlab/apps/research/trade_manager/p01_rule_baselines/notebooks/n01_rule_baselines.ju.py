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
# # trade_manager/p01_rule_baselines · n01: does trade management matter?
#
# **The question:** on simple, well-known entries (a Donchian channel breakout),
# how much does the way a trade is *managed* change the result? Fixed target,
# trailing stops, breakeven, partial closes, time-based tightening: if they all
# land in the same place, a learned manager has little room to do better. If they
# spread out, there's something to learn.
#
# Every result is compared with **random proposals** at the same rate and with the
# same stop rule. The random rows show what "no information" looks like after
# costs (on a pair with a trend, random entries on the trend's side can still
# profit; the conclusions report the two sides separately).
#
# The notebook goes in order:
#
# 1. **Setup**: pairs, years, the source and broker settings (the only cell you edit).
# 2. **What is being tested**: the proposals, how trades execute, the policies.
# 3. **Market data and proposals**: what the entries look like.
# 4. **Results**: summary, real vs random, distributions, equity, years, exits.
# 5. **Trades up close**: replays of single trades under different policies.
# 6. **Conclusions**: a rule-based reading, and the saved result.
#
# The logic lives in `fxtlab.manager` (broker, policies, sources) and in this
# project's `study.py`; the CLI runs the same study over many pairs:
# `pixi run research trade_manager p01_rule_baselines run --help`.

# %% [markdown]
# <hr class="blue">
#
# ## 1. Setup
#
# Edit this cell, then run everything below it.
#
# - `symbols`: pairs, each loaded with every year of 1MIN bars except the lockbox (2024).
#   One pair takes a few hundred MB of memory; for many pairs use the CLI.
# - `years`: `()` = all; or e.g. `tuple(range(2016, 2024))`.
# - `source`: the entry: `DonchianConfig` (channel breakout), `MACrossConfig` (EMA
#   crossover) or `RSIRevertConfig` (RSI leaves an extreme zone), each with its
#   interval, initial stop in ATRs and optional trend filter.
# - `broker`: costs, decision interval, trailing distances, weekend rule.
# - `sides`: `"both"`, or `"long"` / `"short"` to study one side (the random
#   control is then one-sided too, so a pair's drift shows up in it as well).
# - `data="synthetic"` runs everything on a random walk instead of the lake
#   (no data needed; every policy should lose about the spread). It's part of
#   the config hash, so a synthetic run never overwrites a real result.

# %%
from datetime import datetime, UTC

import polars as pl

from fxtlab.manager.broker import BrokerConfig
from fxtlab.manager.policies import Fixed, TrailOnly
from fxtlab.manager.sources import DonchianConfig, MACrossConfig, RSIRevertConfig
from fxtlake.services import get_lake
from fxtlab.apps.research.trade_manager.common import results_dir
from fxtlab.apps.research.trade_manager.p01_rule_baselines import PROJECT
from fxtlab.apps.research.trade_manager.p01_rule_baselines import plots
from fxtlab.apps.research.trade_manager.p01_rule_baselines.config import BaselineConfig
from fxtlab.apps.research.trade_manager.p01_rule_baselines.study import REAL, load_markets, study_from_market

pl.Config.set_tbl_rows(40)
pl.Config.set_tbl_cols(20)
pl.Config.set_fmt_float("mixed")

cfg = BaselineConfig(
    data="lake",                                # "lake" or "synthetic"
    symbols=("EURJPY",),
    sides="both",                               # "both", "long", "short"
    years=(),                                   # () = all years with 1MIN bars, minus exclude_years
    source=DonchianConfig(channel=20, stop_atr=2.0, side_rule="follow"),   # or MACrossConfig(), RSIRevertConfig()
    broker=BrokerConfig(
        decision_minutes=60,                    # the policy acts once an hour
        slippage_pips=0.2,                      # per market fill
        trail_atr=(0.5, 1.0, 2.0),              # tight / mid / wide trailing distance
        partial_close=True,
        flat_on_weekend=True,                   # close Friday 20:00 UTC
    ),
    policies=(),                                # () = default_policies()
    random_seeds=3,
)
SYMBOL = cfg.symbols[0]                         # the pair the single-pair charts show
cfg.label(), cfg.hash

# %% [markdown]
# <hr class="blue">
#
# ## 2. What is being tested
#
# **Proposals** (`fxtlab.manager.sources`), by default the Donchian breakout: on hourly
# mid bars, a long when the close is above the highest high of the previous
# `channel` bars, a short when below the lowest low. Only the first close beyond the
# channel fires (a run of breakout bars is one proposal). The alternatives are an
# EMA crossover (`MACrossConfig`, trend-following) and RSI leaving an extreme zone
# (`RSIRevertConfig`, mean reversion). Initial stop at `stop_atr` × ATR(20 bars) from
# the close. No take-profit: the policy decides how the trade ends. Proposals inside
# `exclude` windows (by default EURCHF under its 2011–2015 floor) are dropped.
#
# **Random control** (`sources.random_entry`). Each hourly close fires with the
# Donchian rate for that pair, random side, same stop rule. Several seeds.
#
# **Execution** (`fxtlab.manager.broker`), the same for every policy:
#
# | rule | detail |
# |---|---|
# | entry | open of the first 1MIN bar at or after the proposal; long buys the ask, short sells the bid, + slippage |
# | R | distance from entry to the initial stop; every result is in R (and bp) |
# | decisions | right after the fill, then at the first minute of every hour; the policy sees the last close, acts at the next open |
# | stops | checked on 1MIN bars between decisions; gap through the stop fills at the open |
# | trailing | anchored where it's set, follows the best price of *earlier* minutes |
# | take-profit | limit order: fills at the level (or better on a gap) |
# | same-minute stop and TP | the stop wins (conservative) |
# | weekend | closed at the first bar after Friday 20:00 UTC; proposals in the window are declined |
#
# **Policies** (`fxtlab.manager.policies`). All take every proposal:

# %%
pl.DataFrame({"policy": [p.name for p in cfg.policy_objects()],
              "what it does": [type(p).__doc__.strip().split("\n")[0] for p in cfg.policy_objects()]})

# %% [markdown]
# <hr class="blue">
#
# ## 3. Market data and proposals
#
# Minute bars (both sides) and hourly bars per pair. With `data="synthetic"`, a
# random walk stands in for each pair.

# %%
mds = load_markets(cfg, get_lake() if cfg.data == "lake" else None)
md = mds[SYMBOL]
{s: (m.years[0], m.years[-1], len(m)) for s, m in mds.items()}

# %% [markdown]
# The proposals per year and side for the first pair, and one week on the chart
# (triangles = entries, dashes = their initial stops).

# %%
from fxtlab.manager.sources import build_proposals

props = build_proposals(md.hours, cfg.source, SYMBOL).filter(~cfg.excluded())
if cfg.side_value:
    props = props.filter(pl.col("side") == cfg.side_value)
(props.group_by(pl.col("time").dt.year().alias("year"))
 .agg(pl.len().alias("proposals"), (pl.col("side") == 1).mean().alias("long_share"))
 .sort("year"))

# %%
week = props["time"][props.height // 2]
plots.proposals_chart(md, props, datetime(week.year, week.month, week.day, tzinfo=UTC), days=5)

# %% [markdown]
# <hr class="blue">
#
# ## 4. Results
#
# Every proposal (real and random) through every policy. A few seconds per
# pair-year.

# %%
res = study_from_market(mds, cfg, progress=lambda m: print(m, end="\r"))
res.episodes.group_by("kind").agg(pl.len().alias("episodes"), pl.col("accepted").sum().alias("trades"))

# %% [markdown]
# ### Summary
#
# Per trade, in R: `net_r` (after spread and slippage), `hit_rate` (net > 0),
# `payoff` (average win / average loss), `giveback_r` (best open profit reached minus
# what was kept), `hours_held`. `t_naive` treats trades as independent; they
# overlap in time, so it overstates.

# %%
res.summary().select("kind", "policy", "trades", "net_r", "t_naive", "hit_rate", "avg_win_r", "avg_loss_r",
                     "payoff", "best_r", "mfe_r", "giveback_r", "cost_bp", "hours_held")

# %% [markdown]
# ### Real vs random
#
# `edge_r` = real minus the mean of the random seeds; `beats` = real is above
# every seed. A policy that only does well on real proposals is using something
# in the entries; one that does equally well on random proposals isn't.

# %%
res.vs_random()

# %%
plots.vs_random(res)

# %%
plots.r_distribution(res)

# %% [markdown]
# ### Over time
#
# Cumulative net R per policy (real proposals, all pairs pooled), then net R per
# trade by year. A policy that's good in one or two years only is a regime, not
# a rule.

# %%
plots.equity(res)

# %%
plots.year_heatmap(res)

# %%
res.by("symbol").select("policy", "symbol", "trades", "net_r", "t_naive", "hit_rate", "payoff")

# %% [markdown]
# Longs and shorts separately (real proposals). With `sides="both"` this is the
# first look at whether the two sides behave differently.

# %%
res.by("side").select("policy", "side", "trades", "net_r", "t_naive", "hit_rate", "payoff", "giveback_r")

# %% [markdown]
# ### How trades end
#
# Share of exits by reason. Many `weekend` or `max_hold` exits mean the policy
# rarely closes trades itself.

# %%
res.exits().pivot(on="exit_reason", index="policy", values="share").fill_null(0)

# %% [markdown]
# <hr class="blue">
#
# ## 5. Trades up close
#
# One real trade replayed minute by minute (exit-side quote), with the stop at
# each decision and every fill. First the best and worst trades of the best
# policy, then one trade under two policies side by side.

# %%
best_pol = res.summary().filter(pl.col("kind") == REAL).sort("net_r", descending=True)["policy"][0]
pol = {p.name: p for p in cfg.policy_objects()}[best_pol]
e = res.episodes.filter((pl.col("kind") == REAL) & (pl.col("policy") == best_pol) & pl.col("accepted")
                        & (pl.col("symbol") == SYMBOL)).sort("net_r")
lookup = props.select("proposal_id", "symbol", "side", "time", "size", "source_id", "confidence", "stop_loss",
                      "take_profit", "target_price")


def proposal(pid: str) -> dict:
    return lookup.filter(pl.col("proposal_id") == pid).row(0, named=True)


best_pol, e.height

# %%
plots.episode_chart(md, proposal(e["proposal_id"][-1]), pol, cfg.broker)

# %%
plots.episode_chart(md, proposal(e["proposal_id"][0]), pol, cfg.broker)

# %% [markdown]
# The same trade (the median one for the best policy) with a fixed 2R target and with a wide trail:

# %%
mid_pid = e["proposal_id"][e.height // 2]
plots.episode_chart(md, proposal(mid_pid), Fixed(tp_r=2.0), cfg.broker)

# %%
plots.episode_chart(md, proposal(mid_pid), TrailOnly(trail="wide"), cfg.broker)

# %% [markdown]
# <hr class="blue">
#
# ## 6. Conclusions
#
# A first reading under fixed rules, the same for every config. Then the saved
# result: `runs/trade_manager/p01_rule_baselines/results/<config hash>/` with the
# tables (parquet), `config.json`, `summary.json` and `brief.md`. It sits outside
# the git-ignored `data/` tree, so it can be committed.

# %%
for line in res.conclusions():
    print("-", line)

# %%
out = res.save(results_dir(PROJECT))
print(out)
print(res.brief()[:3000])

# %% [markdown]
# ### Reading the results
#
# 1. **Random rows first.** On a pair without a strong trend, every policy should
#    lose roughly the spread on random proposals (cost_bp, converted to R). On a
#    trending pair, random longs or shorts can profit; check the per-side line in
#    the conclusions before suspecting the simulator (which is tested on driftless
#    random walks).
# 2. **Real vs random** (`edge_r`, `beats`): this is the entry's contribution under
#    each kind of management. Which policy has the largest edge says which way of
#    managing suits these entries.
# 3. **Spread across policies.** If the real rows sit within a few hundredths of an
#    R of each other, management doesn't matter much for these entries, and an RL
#    manager would mostly be fitting noise. A wide spread is the case for p02.
# 4. **Years and pairs.** Picking the best of seven policies is a selection. Trust
#    it only if it's also the best (or close) in most years and on other pairs.
# 5. **Exits and giveback.** Trailing policies with large `giveback_r` leave profit
#    behind; fixed targets with a low `best_r` cap the runners. That trade-off is
#    exactly what a learned manager would try to read from the market.
