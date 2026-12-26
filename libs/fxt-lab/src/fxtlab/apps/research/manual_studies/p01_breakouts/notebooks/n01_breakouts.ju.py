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
# # manual_studies/p01_breakouts · n01: session-open event study
#
# **The question:** at a session open (London 08:00 local by default), does what
# price did *before* the open say anything about what it does *after*, reliably
# enough to trade once the spread is paid?
#
# The notebook goes in order:
#
# 1. **Setup**: choose pairs, the open time and the windows (the only cell you edit).
# 2. **What is being tested**: the event, the features, the outcomes, the checks.
# 3. **The events**: coverage and one day up close.
# 4. **Results**: paths, conditional probabilities, persistence, speed, box breaks,
#    costs, the cross-pair model.
# 5. **All hypotheses in one table**: multiple-testing correction, holdout, placebo.
# 6. **Conclusions**: a rule-based reading, and the saved result for later comparison.
#
# All the logic is in the project package (`config`, `events`, `analysis`,
# `study`, `plots`), so the CLI can run the same study across many pairs and
# opens: `pixi run research manual_studies p01_breakouts run --help`.

# %% [markdown]
# <hr class="blue">
#
# ## 1. Setup
#
# Edit this cell, then run everything below it.
#
# - `symbols`: pairs studied, one row per pair and day.
# - `cross_symbols`: pairs whose pre-window becomes extra features (cross-pair effects).
# - `open`: a preset (`london`, `new_york`, `tokyo`, `sydney`, `frankfurt`, `ny_equities`)
#   or any `"Area/City HH:MM"`, e.g. `"Europe/London 07:00"`. DST follows the zone.
# - Windows and horizons are in minutes, hit levels in pips.

# %%
from fxtlab.apps.research.manual_studies.p01_breakouts import PROJECT
from fxtlab.apps.research.manual_studies.p01_breakouts import analysis as an
from fxtlab.apps.research.manual_studies.p01_breakouts import plots
from fxtlab.apps.research.manual_studies.p01_breakouts.config import BreakoutConfig
from fxtlab.apps.research.manual_studies.p01_breakouts.events import build_events, load_data
from fxtlab.apps.research.manual_studies.p01_breakouts.study import shuffled_dates, study_from_bars
from fxtlake.services import get_lake
import polars as pl

pl.Config.set_tbl_rows(30)
pl.Config.set_tbl_cols(20)

cfg = BreakoutConfig(
    symbols=("GBPJPY",),
    cross_symbols=("EURJPY", "USDJPY"),
    open="london",
    years=(),                       # () = every year in the lake
    pre_windows=(30, 60, 120),
    box_minutes=60,
    horizons=(5, 15, 30, 60, 120, 240),
    hit_pips=(10, 20, 30, 50),
    holdout_from=None,              # None = last ~30% of years
    model_horizon=60,
)
SYMBOL = cfg.symbols[0]             # the pair the single-pair plots show
W = 60                              # the pre window the single-window plots show
cfg.label(), cfg.hash

# %% [markdown]
# The open in UTC on a winter and a summer day (this is the DST handling):

# %%
from datetime import date
[(d, cfg.open_time.utc(date.fromisoformat(d)).strftime("%H:%M UTC")) for d in ("2024-01-15", "2024-07-15")]

# %% [markdown]
# <hr class="blue">
#
# ## 2. What is being tested
#
# **Event.** Every weekday, $t0 = \text{the open in local time}$. The entry price is the
# open of the 1-minute bar that starts at t0. Days with no bar at $t0$ (holidays)
# or with gaps in the windows are dropped.
#
# **Pre-window** (bars that close before $t0$, so nothing here peeks ahead), for each
# window $w$ in `pre_windows`, all in units of `ATR` (the mean daily range of the
# previous `atr_days` days, so quiet and busy years are comparable):
#
# | feature | meaning |
# |---|---|
# | `ret_w` | price change over the window |
# | `range_w` | high minus low |
# | `rv_w` | realized volatility, sqrt of summed squared 1-minute changes |
# | `pos_w` | where the price sits in the window's range at $t0$ (0 = low, 1 = high) |
# | box | high/low of the last `box_minutes`: the classic "London breakout" box |
# | `x_<PAIR>_*` | the same returns and ranges for the cross pairs |
#
# Each day also gets a direction `dir_w` (sign of `ret_w`) and a strength bucket
# `str_w` (terciles of |`ret_w`|, cut on the training years only).
#
# **Post-window** (from t0), in pips: forward return at each horizon,
# MFE/MAE (best and worst excursion), minutes until ±X pips is first touched,
# which side was touched first, and whether and when the box broke and what
# price did after the break.
#
# **Hypotheses** (each one per pair):
#
# - *continuation*: P(the move after t0 has the same sign as the pre move), by window, strength and horizon.
# - *persistence*: rank correlation of the pre return with the forward return,
#   and of the first leg after t0 with the next leg.
# - *first_hit*: is ±X pips touched first in the pre direction?
# - *box_break*: does trading the box break make money before costs, overall
#   and when the break agrees with the pre direction?
# - *follow*: the mean pips of entering at t0 in the pre direction and exiting at t0 + `model_horizon`.
# - *model*: does a logistic model of the forward sign, from own and cross-pair
#   features, beat shuffled labels in a walk-forward by year?
#
# **Checks** against fooling ourselves:
#
# - **Time holdout**: everything (strength cut points, the model) is fitted on the
#   training years; the last ~30% of years are only scored.
# - **Shuffled-date baseline**: each p-value compares the effect with the same
#   statistic after moving the outcomes to random other days. This keeps drift
#   and fat tails and only breaks the link to the pre-window.
# - **Benjamini–Hochberg**: q-values over the whole table, because ~100 tests at
#   p < 0.05 give ~5 false hits for free.
# - **Consistency**: share of training years with the same sign, and the same
#   hypothesis across pairs.
# - **Costs**: trading effects are compared with the bar spread at t0.
# - **Placebo run**: the whole pipeline on shuffled dates, to see how many
#   "findings" pure noise produces here.

# %% [markdown]
# <hr class="blue">
#
# ## 3. The events

# %%
lake = get_lake()
bars = load_data(lake, cfg)
{s: (b.height, str(b["time"].min()), str(b["time"].max())) for s, b in bars.items()}

# %%
st = study_from_bars(bars, cfg)
fr = st.frame
print(f"{fr.height} events, holdout from {st.holdout_from}; dropped: {st.events.dropped}")
plots.coverage(fr)

# %% [markdown]
# A peek at the event table (one row per pair and day):

# %%
fr.select("symbol", "date", "t0", "split", "atr_pips", "spread_pips", f"ret_{W}", f"range_{W}", "box_pips",
          f"fwd_{cfg.model_horizon}_pips", "brk_side", "brk_min").head(10)

# %% [markdown]
# One day up close. The dotted box is the pre-open box, the dashed lines are the
# first two hit levels around the entry. Change `DAY` to any date in the table.

# %%
DAY = fr.filter(pl.col("symbol") == SYMBOL)["date"][-1]
plots.event_day(bars[SYMBOL], fr, cfg, DAY, SYMBOL)

# %% [markdown]
# <hr class="blue">
#
# ## 4. Results
#
# ### 4a. Average path around the open
#
# Mean price path (pips from entry) for days whose pre-window went up vs down. If
# the lines keep separating after minute 0 the pre move tends to continue; if
# they converge it tends to reverse. The bands are the middle $50\%$ of days:
# compare the gap between the lines with the band width.

# %%
plots.mean_paths(st, W, SYMBOL, split="train")

# %% [markdown]
# ### 4b. Conditional probabilities
#
# - $P(\text{the move after t0 continues the pre direction})$ for each `direction` and `strength bucket` `(1 = smallest pre moves)` and horizon.
# - $50\%$ is no information;
# - hover for the $95\%$ Wilson interval and $n$
# - Look for a row that stays on one side of $50\%$ across horizons, then check it on the holdout (second chart).

# %%
plots.conditional_heatmap(st.conditional, SYMBOL, W, split="train")

# %%
plots.conditional_heatmap(st.conditional, SYMBOL, W, split="test")

# %% [markdown]
# The same as a **transition matrix**: sign of the pre move (rows) vs sign of the
# move after $t0$ (columns), training years.

# %%
an.transition(fr.filter(pl.col("symbol") == SYMBOL), W, cfg.model_horizon)

# %% [markdown]
# ### 4c. Persistence
#
# - Left: rank correlation between the pre-window return and the forward return.
#
# - Right: does the first leg after $t0$ carry on (positive) or snap back (negative)
# in the next leg? Values of $±0.05$ are typical noise at a few hundred days.

# %%
plots.persistence_heatmap(st.persistence, SYMBOL, split="train")

# %% [markdown]
# ### 4d. Speed and hit rates
#
# The share of days on which $+X \text{ pips}$ (solid) or $−X \text{ pips}$ (dotted) had been touched
# by each minute. The gap between solid and dotted is a directional bias; the
# slope is how fast the open moves.

# %%
plots.hit_curves(fr, cfg, SYMBOL, split="train")

# %% [markdown]
# The same in numbers, also split by whether the level is in the pre direction
# ("with pre") or against it:

# %%
(st.hits.filter((pl.col("symbol") == SYMBOL) & (pl.col("split") == "train") & (pl.col("within") == cfg.model_horizon))
 .select("x_pips", "what", "n", "p", "lo", "hi").sort("x_pips", "what"))

# %% [markdown]
# Excursions: best up move vs worst down move within the model horizon, one dot per day.

# %%
plots.excursions(fr, cfg.model_horizon, SYMBOL)

# %% [markdown]
# ### 4e. Box breaks
#
# The classic London breakout: the box is the range of the last `box_minutes`
# before $t0$. How often and how fast it breaks, and where price is at $t0 + H$
# relative to the break level. `mean_net_pips` subtracts the spread.
# Note the break side follows the pre direction partly by construction ($t0$
# sits near the edge the pre move went toward), so that link isn't tested.

# %%
st.box.filter(pl.col("symbol") == SYMBOL)

# %%
plots.box_breaks(fr, SYMBOL)

# %% [markdown]
# ### 4f. Costs: following the pre move
#
# Enter at $t0$ in the pre direction and exit at $t0 + h$. `mean_gross` is before
# costs, `mean_net` after one spread. A negative gross is a fade signal, but a
# fade pays the spread as well: only $|gross|$ above the spread is tradable.

# %%
(st.strategy.filter((pl.col("symbol") == SYMBOL) & (pl.col("str") == 0))
 .pivot(on="split", index=["w", "h"], values="mean_gross").sort("w", "h"))

# %% [markdown]
# The same strategy per year (pick w, h and strength bucket; 0 = all days):

# %%
plots.yearly(an.by_year(fr, w=W, h=cfg.model_horizon, b=0), f"Follow pre{W}, exit t0+{cfg.model_horizon}")

# %% [markdown]
# ### 4g. Cross-pair model
#
# Logistic regression of "up at t0 + model_horizon", fitted on all years before
# each test year (expanding walk-forward). `own` uses this pair's pre-window
# only; `own+cross` adds the cross pairs. AUC 0.5 is a coin flip; the dotted line
# is what shuffled labels reach 95% of the time.

# %%
plots.model_auc(st.model)

# %%
st.model.summary

# %% [markdown]
# Standardized coefficients from a fit on all training years (sign = direction of
# the effect on P(up); size is comparable across features):

# %%
st.model.coefs.sort(pl.col("coef").abs(), descending=True).head(15)

# %% [markdown]
# <hr class="blue">
#
# ## 5. All hypotheses in one table
#
# One dot per hypothesis and pair. Higher is stronger evidence on the training
# years; the dashed line is the Benjamini–Hochberg cut. Colour is the verdict:
#
# - **confirmed**: passes BH, same sign on the holdout with p < 0.10.
# - **holds direction**: passes BH, same sign on the holdout, but weak there.
# - **fails holdout**: passes BH, opposite sign on the holdout.
# - **not significant**: doesn't pass BH on the training years.

# %%
plots.tests_overview(st.tests, cfg.fdr)

# %%
st.tests.select("symbol", "family", "label", "n_train", "effect_train", "q_train", "effect_test", "p_test",
                "years_same_sign", "net_train", "verdict", "covers_spread").head(20)

# %% [markdown]
# **Placebo.** The same pipeline after moving every day's outcomes to a random
# other day. Every "finding" here is noise, so it shows the false-positive rate
# of the whole procedure on this data. Real p-values that pile up near 0 more
# than the placebo's are a sign of real structure, with one caveat: the tests
# share the same days, so one lucky stretch of years lifts many of them at once.
# That is what the holdout and `years_same_sign` columns are for.

# %%
placebo = shuffled_dates(st, seed=1)
placebo.tests["verdict"].value_counts()

# %%
plots.p_histogram(st.tests, placebo.tests)

# %% [markdown]
# With several pairs in `symbols`, this shows how many pairs agree on each hypothesis:

# %%
st.pairs if st.pairs.height else "one pair: run with more symbols to compare"

# %% [markdown]
# <hr class="blue">
#
# ## 6. Conclusions
#
# A first reading under fixed rules, the same for every config, so results from
# different pairs and opens can be compared. It restates the tables; it doesn't
# replace looking at the charts.

# %%
for line in st.conclusions(placebo):
    print("-", line)

# %% [markdown]
# Save the result. Each config gets a folder named by its hash with the tables
# (parquet), `summary.json` and `brief.md`. The brief is a compact markdown
# digest (config, headline numbers, top tests) meant for comparing runs, and
# small enough to hand to an LLM for a second reading later.

# %%
res = st.results()
out = res.save(PROJECT.paths().ensure().data.dir("results"))
print(out)
print(res.brief()[:3000])

# %%
