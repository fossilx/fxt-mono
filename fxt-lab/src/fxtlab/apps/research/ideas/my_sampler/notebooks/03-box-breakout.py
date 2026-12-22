# ---
# jupyter:
#   jupytext:
#     formats: ipynb,py:percent
#     text_representation:
#       extension: .py
#       format_name: percent
#       format_version: '1.3'
#       jupytext_version: 1.19.8
#   kernelspec:
#     display_name: Python 3 (ipykernel)
#     language: python
#     name: python3
# ---

# %% [markdown]
# # my_sampler 03: session box breakout
#
# Notebook 02 found moves clustering around the London open. This turns that into
# a rule and backtests it through the trade manager's broker (bid/ask 1MIN bars,
# spread + slippage, stops checked minute by minute):
#
# - **box**: the 19:00 -> 02:00 New York range (Asian session), or a symmetric
#   ATR box around the 02:00 price
# - **entry**: a touch of the box (fires at that minute's close) or a 15m close
#   outside it; one trade per session
# - **side**: follow the break, fade it, or a **random** side at the same times
#   (the control: same timing and stops, no information from the break's direction)
# - **exit**: stop at the opposite edge by default, take-profit in R or none,
#   optional trail, and flat by 12:00 New York
#
# Pick on **2013-2020**, then look once at **2021-2024**.

# %% [markdown]
# ## notebook setup

# %%
# %load_ext autoreload
# %autoreload 2

# %%
import os
os.environ['JUPYTER_COLUMNS'] = "90"

import rich
from rich import print as rprint
from rich.theme import Theme

rich.reconfigure(theme=Theme({
    "repr.path": "#7dcfff",
    "repr.filename": "bold #7dcfff",
}))

# %% [markdown]
# <hr class="green">
#
# ## imports

# %%
from itertools import product

import plotly.express as px
import polars as pl

from fxtlake.services import get_lake
from fxtlab.manager.broker import BrokerConfig, EpisodeSet, run_policy
from fxtlab.manager.market import MarketData
from fxtlab.manager.metrics import clustered_mean, daily_r, exit_mix, summarize
from fxtlab.manager.policies import SessionExit
from fxtlab.manager.sources import SessionBoxConfig, session_box_proposals, session_boxes

# %% [markdown]
# ## settings

# %%
LAKE = get_lake()
symbol = "GBPUSD"
years = list(range(2013, 2024))
IN_SAMPLE = (2013, 2020)
OUT_SAMPLE = (2021, 2024)

BASE = SessionBoxConfig(
    tz="America/New_York",
    box_start="19:00", box_end="02:00",     # the Asian range, up to 07:00 / 08:00 London
    trade_end="07:00",                      # no new trades after this
)
FLAT_BY = "12:00"                           # every trade closed by this (New York)
BROKER = BrokerConfig(decision_minutes=15, flat_on_weekend=True)

# %%
#loads 1MIN + 1HOUR bars for every year (a minute or so, a few GB of RAM)
md = MarketData.load(LAKE, symbol, years=years)
md

# %% [markdown]
# <hr class="blue">
#
# ## the boxes
# How tall the Asian range is, and how often each side breaks before 07:00.

# %%
boxes = session_boxes(md, BASE).with_columns(pl.col("session").dt.year().alias("year"))
boxes.select(
    pl.len().alias("sessions"),
    pl.col("height_pips").median().alias("median height (pips)"),
    pl.col("height_atr").median().alias("median height (ATR)"),
    pl.col("up_time").is_not_null().mean().alias("P(break up)"),
    pl.col("down_time").is_not_null().mean().alias("P(break down)"),
    (pl.col("up_time").is_not_null() & pl.col("down_time").is_not_null()).mean().alias("P(both)"),
)

# %%
fig = px.box(boxes, x="year", y="height_pips", points=False,
             title=f"{symbol}: Asian range ({BASE.box_start}-{BASE.box_end} NY) height per session")
fig.update_xaxes(type="category")
fig.show()

# %% [markdown]
# <hr class="blue">
#
# ## the grid
# Every combination below, each with each exit policy. ~1-2s per run on 12 years.

# %%
SOURCES = [
    BASE.model_copy(update={"box": box, "entry": entry, "side_rule": side, "stop_box": stop_box})
    for box, entry, side, stop_box in product(
        ["range"], ["touch", "close"], ["follow", "fade", "random"], [1.0, 0.5],
    )
] + [
    BASE.model_copy(update={"box": "symmetric", "box_atr": k, "entry": "close", "side_rule": side})
    for k, side in product([1.0, 2.0], ["follow", "fade", "random"])
]
POLICIES = [
    SessionExit(end=FLAT_BY),                       # no target: stop or 12:00
    SessionExit(end=FLAT_BY, tp_r=1.5),
    SessionExit(end=FLAT_BY, tp_r=2.0),
    SessionExit(end=FLAT_BY, trail="mid"),          # trail 1 ATR from the start
]
len(SOURCES) * len(POLICIES)

# %%
runs = []
for cfg in SOURCES:
    props = session_box_proposals(md, cfg)
    for pol in POLICIES:
        res = run_policy(props, md, pol, BROKER, record_steps=False)
        runs.append(res)
eps = EpisodeSet.concat(runs).episodes.with_columns(
    pl.col("time").dt.year().alias("year"),
    pl.when(pl.col("time").dt.year() <= IN_SAMPLE[1]).then(pl.lit("in")).otherwise(pl.lit("out")).alias("sample"),
)
eps.height

# %% [markdown]
# ### in-sample results
# `net_r` is per trade after costs; `t_week` is the t-stat with trades grouped by
# week (more honest than `t_naive`). The random rows are the bar to beat:
# a rule is only interesting where it clearly beats random **with the same box,
# entry and stop**.

# %%
def table(df: pl.DataFrame) -> pl.DataFrame:
    s = summarize(df, by=("source_id", "policy"))
    t = [
        (src, pol, *clustered_mean(g.filter(pl.col("accepted")), "net_r"))
        for (src, pol), g in df.group_by("source_id", "policy")
    ]
    tw = pl.DataFrame(t, schema=["source_id", "policy", "_m", "_se", "t_week"], orient="row").drop("_m", "_se")
    return (
        s.join(tw, on=["source_id", "policy"])
        .select("source_id", "policy", "trades", "net_r", "t_week", "hit_rate", "payoff", "net_bp", "cost_bp",
                "hours_held")
        .sort("net_r", descending=True)
    )


ins = table(eps.filter(pl.col("sample") == "in"))
with pl.Config(tbl_rows=60, tbl_width_chars=200, fmt_str_lengths=60):
    print(ins)

# %% [markdown]
# ### follow vs fade vs random, side by side
# Same box / entry / stop / exit, only the side rule differs.

# %%
paired = (
    ins.with_columns(
        pl.col("source_id").str.extract(r"_(follow|fade|random)").alias("side_rule"),
        pl.col("source_id").str.replace(r"_(follow|fade|random)(_s\d+)?", "").alias("setup"),
    )
    .pivot(on="side_rule", index=["setup", "policy"], values="net_r")
    .with_columns((pl.col("follow") - pl.col("random")).alias("follow - random"),
                  (pl.col("fade") - pl.col("random")).alias("fade - random"))
    .sort("follow - random", descending=True)
)
with pl.Config(tbl_rows=40, tbl_width_chars=200, fmt_str_lengths=60):
    print(paired)

# %% [markdown]
# ### pick one (in-sample only), then check it

# %%
best = ins.filter(~pl.col("source_id").str.contains("random")).row(0, named=True)
best_src, best_pol = best["source_id"], best["policy"]
best_cfg = next(c for c in SOURCES if c.label == best_src)
rprint(f"[bold]picked[/]: {best_src} / {best_pol}")

pick = eps.filter((pl.col("source_id") == best_src) & (pl.col("policy") == best_pol))
ctrl_src = best_src.replace("_follow", "_random_s0").replace("_fade", "_random_s0")
ctrl = eps.filter((pl.col("source_id") == ctrl_src) & (pl.col("policy") == best_pol))
summarize(pl.concat([pick, ctrl]), by=("source_id", "sample"))

# %%
summarize(pick, by=("year",)).select("year", "trades", "net_r", "hit_rate", "payoff", "total_r")

# %%
curve = daily_r(pl.concat([pick, ctrl]).with_columns(pl.col("source_id").alias("policy")))
fig = px.line(curve, x="date", y="cum_r", color="policy", title=f"{symbol}: cumulative R, picked rule vs random side")
fig.add_vline(x=f"{OUT_SAMPLE[0]}-01-01", line_dash="dash", annotation_text="out of sample")
fig.show()

# %%
exit_mix(pick)

# %% [markdown]
# <hr class="orange">
#
# ## does a tight box help?
# Net R of the picked rule by how tall its box was (in ATRs), in quintiles.
# If tight boxes do clearly better, `max_box_atr` is a filter worth testing.
# (A symmetric box is always `box_atr` tall, so this only says something for range boxes.)

# %%
pick_boxes = session_boxes(md, best_cfg)
by_box = (
    pick.filter(pl.col("accepted"))
    .with_columns(pl.col("time").dt.convert_time_zone(BASE.tz).dt.date().alias("session"))
    .join(pick_boxes.select("session", "height_atr"), on="session", how="inner")
    .with_columns(pl.col("height_atr").qcut(5, labels=[f"q{i}" for i in range(1, 6)]).alias("box_q"))
    .group_by("box_q", "sample")
    .agg(pl.len().alias("trades"), pl.col("net_r").mean(), pl.col("height_atr").median().alias("median_atr"))
    .sort("sample", "box_q")
)
by_box

# %% [markdown]
# ## notes
# - The touch entry fills at the close of the minute that touched the box, a bit
#   worse than a resting stop order would.
# - The broker floors stops at `min_stop_atr` ATR / `min_stop_bp`: check
#   `stop_source` in the episodes if a box is very tight.
# - Many rows were tried, so the best in-sample row is flattered. Only the
#   out-of-sample years, and the gap to the random control, say much.
# - Next: other pairs (EURUSD, EURGBP), the NY open (box 06:00-08:00, flat by
#   16:00), and a box-height filter.

# %%
