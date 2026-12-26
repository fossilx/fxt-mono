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
# # my_sampler 02: both sides
#
# Buy **and** sell moves from the grid, with:
# - the **trough** (where each move really began) instead of only the grid start
# - a **volatility-scaled threshold** next to the fixed one, so "a big move" means
#   the same thing in quiet and busy years
# - **labels on the grid** (`label_windows`): for every grid point, is a move
#   coming within the horizon? The base rates by hour of the week are the
#   baseline any signal has to beat.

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
from rich.panel import Panel
from rich.theme import Theme

rich.reconfigure(theme=Theme({
    "repr.path": "#7dcfff",
    "repr.filename": "bold #7dcfff",
}))

# %% [markdown]
# <hr class="green">

# %% [markdown]
# ## imports

# %%
import sys
import inspect
from pathlib import Path

import fxtlab
import fxtlab.apps
from fxtlab.settings import get_settings

project_root: Path = get_settings().paths.root
logger = fxtlab.apps.create_logger("in-jupyter")

rprint(Panel(
    f"\n- [bold orchid2]project root[/]: {project_root}"
    f"\n- [bold green]python[/]: [gray50]{sys.version[:60]}..[/]"
    f"\n- [bold turquoise2]fxtlab[/]: {Path(inspect.getfile(fxtlab)).relative_to(project_root)}",
    title="[bold]env info[/]",
))

# %%
from datetime import UTC, datetime, timedelta

import plotly.express as px
import polars as pl

from fxtlake.services import get_lake
from fxtlab.research import plots
from fxtlab.research.aggregators import (
    add_range_threshold,
    label_windows,
    lake_grid_windows,
    lake_moves,
    pip_size,
)

# %% [markdown]
# ## settings
# `price="mid"` here: with both sides, bid would favour one of them.

# %%
LAKE = get_lake()
symbol = "GBPUSD"
duration = timedelta(hours=4)
dt = timedelta(minutes=5)
price = "mid"                       # bid|mid|ask
years = list(range(2013, 2025))     # must be iterable of ints
pip = pip_size(symbol)

FIXED_PIPS = 30                     # the fixed threshold, as in 01
K = 1.0                             # scaled threshold: K x the median 4h range ...
LOOKBACK = timedelta(days=20)       # ... over the windows that ended in this lookback
MAX_DURATION = timedelta(days=5)    # cap a move, or a strong trend can last months
HORIZON = timedelta(hours=1)        # label: does a move begin within this of the grid point?

# %%
#takes ~20-30s
grid = lake_grid_windows(LAKE, symbol, duration=duration, dt=dt, price=price, years=years)
grid.head()

# %% [markdown]
# <hr class="blue">
#
# ## thresholds
# The scaled threshold only uses windows that **ended** before each window
# starts, so it never looks ahead. It's null for the first `LOOKBACK` of data.

# %%
grid = add_range_threshold(grid, pip=pip, k=K, lookback=LOOKBACK, name="threshold_pips")

daily = (
    grid.group_by_dynamic("t_start", every="1d")
    .agg(pl.col("threshold_pips").median())
    .drop_nulls()
)
fig = px.line(daily, x="t_start", y="threshold_pips",
              title=f"{symbol}: scaled threshold ({K} x median {duration} range, {LOOKBACK.days}d lookback)")
fig.add_hline(y=FIXED_PIPS, line_dash="dash", annotation_text=f"fixed {FIXED_PIPS} pips")
fig.update_layout(xaxis_title=None, yaxis_title="pips")
fig.show()

# %% [markdown]
# <hr class="blue">
#
# ## moves, both sides
# Each side is its own scan, so a buy and a sell move can overlap in time.

# %%
moves_fixed = lake_moves(LAKE, symbol, grid, side="both", n_pips=FIXED_PIPS, price=price,
                         max_duration=MAX_DURATION)
moves_scaled = lake_moves(LAKE, symbol, grid, side="both", n_pips="threshold_pips", price=price,
                          max_duration=MAX_DURATION)

moves = pl.concat([
    moves_fixed.with_columns(pl.lit(f"fixed {FIXED_PIPS}").alias("threshold")),
    moves_scaled.with_columns(pl.lit(f"scaled x{K}").alias("threshold")),
])
moves.group_by("threshold", "side", "status").len().sort("threshold", "side", "status")

# %% [markdown]
# ### moves per year
# With a fixed threshold the counts mostly follow how volatile each year was;
# the scaled one should be much flatter.

# %%
per_year = (
    moves.group_by(pl.col("start_time").dt.year().alias("year"), "side", "threshold")
    .len(name="moves")
    .sort("year")
)
fig = px.bar(per_year, x="year", y="moves", color="side", barmode="group", facet_row="threshold",
             color_discrete_map={"buy": plots.COLORS["up"], "sell": plots.COLORS["down"]},
             title=f"{symbol}: moves per year")
fig.update_xaxes(type="category")
fig.show()

# %% [markdown]
# ### size of the moves: trough to peak

# %%
fig = px.histogram(moves.filter(pl.col("move_pips") <= 300), x="move_pips", color="side",
                   facet_row="threshold", barmode="overlay", nbins=150,
                   color_discrete_map={"buy": plots.COLORS["up"], "sell": plots.COLORS["down"]},
                   title=f"{symbol}: move_pips (trough -> peak)")
fig.update_layout(bargap=0)
fig.show()

# %% [markdown]
# ### how far the trough is from the grid start
# How much of the old `start_time -> cross_time` span was really part of the
# lead-up (0 = nothing went lower/higher before the move).

# %%
lag = moves.with_columns(
    (pl.col("trough_time") - pl.col("start_time")).dt.total_minutes().alias("start_to_trough_min"),
    (pl.col("cross_time") - pl.col("trough_time")).dt.total_minutes().alias("trough_to_cross_min"),
)
fig = px.histogram(lag, x="start_to_trough_min", color="side", facet_row="threshold", barmode="overlay",
                   nbins=int(duration / timedelta(minutes=5)),
                   color_discrete_map={"buy": plots.COLORS["up"], "sell": plots.COLORS["down"]},
                   title="minutes from the grid start to the trough")
fig.update_layout(bargap=0)
fig.show()
lag.group_by("threshold", "side").agg(
    pl.col("start_to_trough_min").median(), pl.col("trough_to_cross_min").median(),
).sort("threshold", "side")

# %% [markdown]
# ### on the chart
# Circles mark the troughs. Buy moves are green (peak marker above), sell moves red (peak below).

# %%
fig = plots.lake_moves_figure(
    LAKE, symbol, moves_scaled,
    start=datetime(2016, 6, 20, tzinfo=UTC),
    end=datetime(2016, 7, 1, tzinfo=UTC),
    show_trough=True,
)
fig.show()

# %% [markdown]
# <hr class="orange">
#
# ## labels on the grid
# Every grid point gets `buy_ahead` / `sell_ahead` / `move_ahead`: does a
# (scaled) move's trough fall within `HORIZON` of it? This is what a signal
# generator has to predict, using only data up to `t_start`.

# %%
labeled = label_windows(grid.drop_nulls("threshold_pips"), moves_scaled, horizon=HORIZON)
labeled.select(
    pl.len().alias("grid points"),
    pl.col("buy_ahead").mean().alias("P(buy ahead)"),
    pl.col("sell_ahead").mean().alias("P(sell ahead)"),
    pl.col("move_ahead").mean().alias("P(any ahead)"),
)

# %% [markdown]
# ### the baseline: base rate by hour of the week (New York time)
# Hour 0 is Sunday 17:00 NY, the week's open. If session opens and the London /
# New York overlap stand out every year, that's the bar a model has to clear.

# %%
how = (
    labeled.with_columns(pl.col("t_start").dt.convert_time_zone("America/New_York").alias("_ny"))
    .with_columns(
        ((pl.col("_ny").dt.weekday() % 7) * 24 + pl.col("_ny").dt.hour() - 17).alias("hour_of_week"),
        pl.col("t_start").dt.year().alias("year"),
    )
)
by_hour = (
    how.group_by("hour_of_week")
    .agg(pl.col("buy_ahead").mean().alias("buy"), pl.col("sell_ahead").mean().alias("sell"))
    .sort("hour_of_week")
    .unpivot(index="hour_of_week", variable_name="side", value_name="rate")
)
fig = px.line(by_hour, x="hour_of_week", y="rate", color="side",
              color_discrete_map={"buy": plots.COLORS["up"], "sell": plots.COLORS["down"]},
              title=f"{symbol}: share of grid points with a move starting within {HORIZON}")
fig.update_xaxes(dtick=24, title="hours since the week's open (Sun 17:00 NY)")
fig.show()

# %% [markdown]
# Is the pattern stable? One line per year (any side).

# %%
by_year = (
    how.group_by("year", "hour_of_week")
    .agg(pl.col("move_ahead").mean().alias("rate"))
    .sort("year", "hour_of_week")
)
fig = px.line(by_year, x="hour_of_week", y="rate", color="year",
              title=f"{symbol}: P(move ahead) by hour of the week, per year")
fig.update_xaxes(dtick=24, title="hours since the week's open (Sun 17:00 NY)")
fig.show()

# %% [markdown]
# ## next
# - features from data at or before `t_start` only: trailing `hl_range`
#   (compression), `tick_count`, `spread_start`, time of week, time to the next
#   scheduled release
# - a classifier for `move_ahead`, judged against the hour-of-week base rate,
#   with purged / walk-forward splits (neighbouring grid points share labels)

# %%

# %% [markdown]
# To see the real timing, chart when moves actually began instead of the label rate:

# %%
by_start = (
    moves_scaled.with_columns(
        pl.col("trough_time").dt.convert_time_zone("America/New_York").dt.hour().alias("ny_hour")
    )
    .group_by("ny_hour", "side").len()
    .sort("ny_hour")
)
px.bar(by_start, x="ny_hour", y="len", color="side", barmode="group").show()

# %%
