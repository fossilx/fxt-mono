# ---
# jupyter:
#   jupytext:
#     formats: ipynb,py:percent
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
# # Notebook Template Header (v2)

# %% [markdown] jp-MarkdownHeadingCollapsed=true
# #### styles (basic styling stuff for reference)
# You can collapse the info later when it isn't needed.

# %% [markdown]
# Custom HRs:
# <hr class="light-green">
# <hr class="green">
# <hr class="blue">
# <hr class="yellow">
# <hr class="orange">
# <hr class="pink">
# <hr class="red">
#
# variants:
# <hr class="yellow thin">
# <hr class="pink thick">

# %% [markdown]
# Custom text colors: <br>
# <span class="light-green">LIGHT-GREEN</span>
#  | <span class="green">GREEN</span>
#  | <span class="blue">BLUE</span>
#  | <span class="yellow">YELLOW</span>
#  | <span class="orange">ORANGE</span>
#  | <span class="pink">PINK</span>
#  | <span class="red">RED</span>

# %%

# %% [markdown]
# ## notebook setup
# use these at the top of your notebooks

# %%
#JUPYTER EXTENSION DIRECTIVES
#use these so it automatically reloads local packages
# %load_ext autoreload
# %autoreload 2

# %% [markdown]
# <hr>

# %% [markdown]
# #### configure rich output for jupyter

# %%
import os
#control the width of the output
os.environ['JUPYTER_COLUMNS'] = "90"

import rich
from rich import print as rprint
from rich.theme import Theme
from rich.panel import Panel
#fix rich rendering (to stop hard-to-read color output)

rich.reconfigure(
    theme=Theme({
        "repr.path": "#7dcfff",
        "repr.filename": "bold #7dcfff",
    }),
    #width=70
)

# %%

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

#init basic
project_root:Path = get_settings().paths.root
logger = fxtlab.apps.create_logger("in-jupyter")


rprint(Panel(
    f"\n- [bold orchid2]project root[/]: {project_root}"
    "\n- [bold green]python[/]:"
    f"\n  - [bold]version[/]: [gray50]{sys.version[:60]}..[/]"
    f"\n  - [bold]executable[/]: {Path(sys.executable).relative_to(project_root)}"
    "\n- [orange1]my packages[/]:"
    f"\n  - [bold turquoise2]fxtlab[/]: {Path(inspect.getfile(fxtlab)).relative_to(project_root)}"
    f"\n  - [bold bright_cyan]fxtlab.apps[/]: {Path(inspect.getfile(fxtlab.apps)).relative_to(project_root)}",
    title="[bold]env info[/]",
    #title_align="left"
))

# %%
from fxtlab.utils import is_notebook
if(is_notebook()):
    #print(f"In notebook? {is_notebook()}")
    #logger = fxtlab.apps.create_logger("in-jupyter")
    #logger.debug("You are in a [bold]jupyter[/] notebook")
    logger.debug("Debugging [bold cyan]variable[/bold cyan] values...")
    logger.info("Processing complete! Everything looks [bold green]good[/bold green].")
    logger.warning("High memory usage: [yellow]85%[/yellow]")
    logger.error("Failed to connect to [red underline]database[/red underline].")
    logger.critical("System crash imminent!")

# %%

# %%

# %%
list(range(2013,2025))

# %% [markdown]
# ## settings

# %%
from datetime import datetime, timedelta, UTC
from fxtlake.services import get_lake
from fxtlab.research.aggregators import lake_grid_windows

def pip_size(symbol: str) -> float:
    return 0.01 if symbol.endswith("JPY") else 0.0001

#required inputs
LAKE = get_lake()
symbol = "GBPUSD"
duration = timedelta(hours=4)
dt = timedelta(minutes=5)
price = "bid" #bid|mid|ask, default: mid
years = list(range(2013,2025)) # must be iterable of ints

# %%
#takes ~20-30s
grid = lake_grid_windows(LAKE, symbol, duration=duration, dt=dt, price=price, years=years)
grid.head()

# %% [markdown]
# ### view hist of <span class="orange">**pip returns**</span>

# %%
import plotly.express as px
import polars as pl

def pip_return_hist(df, 
        return_limit:int|None=200, 
        start:datetime|None=None,
        end:datetime|None=None
    ):
    pips = (
        df.filter(pl.col("open").is_not_null() & pl.col("close").is_not_null())
        .with_columns(((pl.col("close") - pl.col("open")) / pip_size(symbol)).alias("pips"))
    )
    if(return_limit is not None):
        pips = (pips.filter(pl.col("pips").abs() <= return_limit))
    if(start is not None):
        pips = ( pips.filter(pl.col("t_start") >= start) )
    if(end is not None):
        pips = ( pips.filter(pl.col("t_end") <= end) )

    first = pips['t_start'].min()
    last  = pips['t_start'].max()
    
    fig = px.histogram(
        pips,
        x="pips",
        nbins=200,
        title=f"{symbol} pip return per window (close - open) - {first.date()} to {last.date()}",
    )
    fig.update_layout(xaxis_title="pips", yaxis_title="windows", bargap=0)
    fig.show()



# %%
pip_return_hist(grid)

# %%
pip_return_hist(grid, start=datetime(2023,1,1, tzinfo=UTC))

# %%

# %% [markdown]
# ### <span class="orange">isolate the moves</span>

# %%
from fxtlab.research.aggregators import lake_buy_moves

# %%
moves = lake_buy_moves(LAKE, symbol, grid, n_pips=30)

# %%
from fxtlab.research import plots

fig = plots.lake_moves_figure(
    LAKE, symbol, moves,
    start=datetime(2013, 1, 1, tzinfo=UTC),
    end=datetime(2013, 3, 1, tzinfo=UTC),
)
fig.show()


# %%

# %%
def peak_pips_hist(moves_df):
    first = moves_df['window_start'].min()
    last  = moves_df['window_end'].max()
    
    fig = px.histogram(
        moves_df,
        x="peak_pips",
        #nbins=200,
        title=f"{symbol} : peak pips for buy moves ~ {first.date()} to {last.date()}",
        
    )
    fig.update_layout(xaxis_title="peak pips", yaxis_title="windows", bargap=0)
    fig.show()
#


# %%
peak_pips_hist(moves)


# %%
def peaks_per_year(moves_df, levels=(50,100,200)):
    """ moves per year with peak_pips above each of `levels` """
    per_year = (
        moves_df.with_columns(pl.col("start_time").dt.year().alias("year"))
        .group_by("year")
        .agg(*[(pl.col("peak_pips") > k).sum().alias(f">{k}") for k in levels])
        .sort("year")
        .unpivot(index="year", variable_name="peak", value_name="moves")
    )
    fig = px.bar(per_year, x="year", y="moves", color="peak", barmode="group")
    fig.update_xaxes(type="category")
    fig.show()
    # per_year = (
    #     moves_df.filter(pl.col("peak_pips") > min_move)
    #     .group_by(pl.col("start_time").dt.year().alias("year"))
    #     .len(name="moves")
    #     .sort("year")
    # )

    # fig = px.bar(per_year, x="year", y="moves", title=f"Moves with peak_pips > {min_move} per year")
    # fig.update_xaxes(type="category")   # one bar per year, no 2015.5 ticks
    # fig.show()


# %%
peaks_per_year(moves)

# %%
peaks_per_year(moves, levels=(100,))

# %%

# %%

# %%
