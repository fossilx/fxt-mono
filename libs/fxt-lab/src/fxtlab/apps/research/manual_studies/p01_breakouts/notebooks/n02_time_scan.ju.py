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
# # manual_studies/p01_breakouts · n02: time-of-day scan
#
# **The question:** n01 studies one open time in depth. This notebook asks the
# question before that: *at which times of day* does price behave in a
# repeatable way? It treats every slot of the day (every 15 minutes by default)
# as a candidate "open", measures the same things at each, for each weekday
# too, and ranks the slots by how consistent they are.
#
# The notebook goes in order:
#
# 1. **Setup**: pairs, time zone, slot spacing and windows (the only cell you edit).
# 2. **What is being tested**, and the protocol (the steps).
# 3. **The data**: how many days each slot has.
# 4. **Results across the day**: activity, drift, continuation, box breaks.
# 5. **All slots in one table**: multiple-testing correction, holdout, years, placebo.
# 6. **Drill-down**: the best slot, run through the full n01 study.
# 7. **Conclusions**, a guide to reading them, and the saved result.
#
# The logic is in `p01_breakouts/scan.py`; the notebook only calls it and plots.

# %% [markdown]
# <hr class="blue">
#
# ## 1. Setup
#
# - `symbols`: each pair is scanned on its own.
# - `tz`: the slots are wall-clock times in this zone. Use the zone of the
#   session you care about, so its open stays in the same slot all year
#   (Europe/London: 08:00 is the London open in winter and in summer).
# - `step`: minutes between slots (15 gives 96 slots a day, x 6 for "all days" + each weekday).
# - `pre_minutes` / `post_minutes`: the window before each slot (also the box) and after it.
# - `fdr`: the false discovery rate for Benjamini–Hochberg. With thousands of tests, 0.05 is a good default.

# %%
from fxtlab.apps.research.manual_studies.p01_breakouts import PROJECT, plots
from fxtlab.apps.research.manual_studies.p01_breakouts.scan import ScanConfig, load_scan_data, scan_from_bars, top_slots
from fxtlake.services import get_lake
import polars as pl

pl.Config.set_tbl_rows(30)
pl.Config.set_tbl_cols(20)

cfg = ScanConfig(
    symbols=("GBPJPY",),
    years=(),                   # () = every year in the lake
    tz="Europe/London",
    step=15,
    first_slot="00:00",         # e.g. "05:00" to skip the quiet Asian night
    last_slot="23:59",
    pre_minutes=60,
    post_minutes=60,
    big_pips=30,                # "a big move": post range at least this many pips
    holdout_from=None,          # None = last ~30% of years
    fdr=0.05,
)
SYMBOL = cfg.symbols[0]
print(cfg.label(), "·", len(cfg.slot_minutes), "slots ·", cfg.hash)

# %% [markdown]
# <hr class="blue">
#
# ## 2. What is being tested
#
# For every trading day and every slot t0 (local time), with W = `pre_minutes` and H = `post_minutes`:
#
# | measure | meaning |
# |---|---|
# | `pre_ret`, `pre_range` | change and high-low over [t0 − W, t0), in pips. The pre window is also the **box** |
# | `post_ret`, `post_range` | change and high-low over [t0, t0 + H), in pips |
# | `post_mfe`, `post_mae` | best and worst excursion from the entry (the last close before t0) |
# | `brk_side`, `brk_follow` | the first break of the box after t0 (up/down/none), and how far beyond the break level price is at t0 + H |
# | `atr_pips`, `spread_pips` | daily ATR (previous 14 days) and the spread at t0 |
#
# **Activity** (descriptive, not tested): median post range in pips and in ATR,
# *expansion* = post range / pre range (above 1: the market wakes up at this
# slot), share of days with a big move, and how often the box breaks. Intraday
# volatility patterns are real and well known; the useful part is *where* they start.
#
# **Hypotheses**, for each pair, slot and weekday (plus "all" weekdays):
#
# - **drift**: is the mean move after t0 different from 0? (time-of-day seasonality)
# - **continuation**: does the move after t0 share the pre move's sign more (or less) often than chance?
#   Positive = momentum, negative = reversal.
# - **box_break**: after the box breaks, does price carry on beyond the break level (positive)
#   or fall back (negative, a false break)?
#
# ### The protocol (the steps)
#
# 1. **Split by time.** The last ~30% of years are a holdout. Everything is
#    ranked on the training years; the holdout is only scored.
# 2. **Measure every slot.** One row per (pair, day, slot) with the measures above.
# 3. **Test every slot x weekday x hypothesis** on the training years
#    (normal-approximation p-values; with a few hundred days per cell they are accurate).
# 4. **Correct for the search.** Benjamini–Hochberg over the *whole* table
#    (~1,700 tests per pair). At p < 0.05 you'd expect ~85 false hits from noise alone; BH keeps the
#    expected share of false discoveries among the passes at `fdr`.
# 5. **Check on the holdout.** A pass whose holdout effect has the same sign and p < 0.10 is
#    *confirmed*; same sign but weak is *holds direction*; opposite sign is *fails holdout*.
# 6. **Check the years.** `years_same_sign` = share of training years with the same sign.
#    A real pattern shows up in most years, not in one big year.
# 7. **Check the noise floor.** The placebo moves each slot's outcomes to random other days and
#    reruns the continuation tests: what pure noise passes on this data.
# 8. **Check costs.** `covers_spread`: is the move per trade bigger than the spread, on both splits?
# 9. **Drill down.** Take the best slot to the n01 study for the full picture (paths,
#    strength buckets, hit rates, the model).

# %% [markdown]
# <hr class="blue">
#
# ## 3. The data

# %% [markdown]
# Split the data into two groups:
#
# - training group
# - testing group

# %%
lake = get_lake()
bars = load_scan_data(lake, cfg)
{s: (b.height, str(b["time"].min()), str(b["time"].max())) for s, b in bars.items()}

# %%
sc = scan_from_bars(bars, cfg)
fr = sc.frame
print(f"{fr.height:,} (day x slot) rows; holdout from {sc.holdout_from}")
fr.group_by("symbol", "split").agg(pl.col("date").n_unique().alias("days"), pl.col("slot").n_unique().alias("slots"))

# %% [markdown]
# Days per slot. Slots near the weekly open and close (Sunday night, Friday
# night) have fewer days, because their windows run into the weekend gap and
# are dropped. Cells with fewer than `min_n` training days aren't tested.

# %%
plots.activity_profile(sc.slots.with_columns(pl.col("n").cast(pl.Float64)), "n", title="Training days per slot")

# %% [markdown]
# <hr class="blue">
#
# ## 4. Results across the day
#
# ### 4a. Activity: where do moves start?
#
# Median range after each slot, in ATR units (comparable across years and
# pairs). Look for the slots where it steps up: those are the candidates for a breakout.

# %%
plots.activity_profile(sc.slots, "range_atr_med", title="Median post range / daily ATR")

# %% [markdown]
# #### Expansion = post range / pre range. 
#
# > Above 1 the next hour is busier than the
# last: the market is waking up. The peaks mark session opens and data releases
# (e.g. 13:30 London for US data in winter).

# %%
plots.activity_profile(sc.slots, "expansion_med", title="Median expansion (post range / pre range)")

# %% [markdown]
# This tells us how many (what %) of the 15min intervals? had a range of at least `cfg.big_pips`
#
# Makes sense that GBPJPY is most active during london market hours

# %%
plots.activity_profile(sc.slots, "p_big", title=f"Share of days with a post range of at least {cfg.big_pips:g} pips")

# %% [markdown]
# The same by weekday (darker = busier). A column that is dark on every row is
# a daily event; a single dark cell is a weekday one (e.g. a weekly release).

# %%
plots.weekday_heatmap(sc.slots, SYMBOL, "range_atr_med")

# %% [markdown]
# ### 4b. Drift: does price lean one way after this time?
#
# Top: mean move after each slot in pips, training years (bars) and holdout
# (dots). Bottom: the evidence, coloured by verdict; the dashed line is the BH
# cut for the whole scan. Real seasonality has the dots on the same side as the bars.

# %%
plots.slot_evidence(sc.tests, SYMBOL, "drift", fdr=cfg.fdr)

# %%
plots.weekday_heatmap(sc.tests, SYMBOL, "effect_train", family="drift", diverging=True,
                      title=f"{SYMBOL}: mean pips after each slot by weekday (● confirmed, ○ holds direction)")

# %% [markdown]
# ### 4c. Continuation: momentum or reversal after the pre move?
#
# The effect is the agreement rate minus what chance gives with the same mix of
# ups and downs: +0.05 means the post move followed the pre move 5 percentage
# points more often than chance. Negative = reversal.

# %%
plots.slot_evidence(sc.tests, SYMBOL, "continuation", fdr=cfg.fdr)

# %%
plots.weekday_heatmap(sc.tests, SYMBOL, "effect_train", family="continuation", diverging=True,
                      title=f"{SYMBOL}: continuation (agreement − chance) by weekday")

# %% [markdown]
# ### 4d. Box breaks: do breaks carry on?
#
# How often the pre box breaks within the post window, and, after a break, the
# mean pips beyond the break level at t0 + H. Positive = breakouts follow
# through, negative = false breaks. The spread is not subtracted here;
# `covers_spread` in the tables does that.

# %%
plots.activity_profile(sc.slots, "p_break", title="Share of days the pre box breaks within the post window")

# %%
plots.slot_evidence(sc.tests, SYMBOL, "box_break", fdr=cfg.fdr)

# %%
plots.weekday_heatmap(sc.tests, SYMBOL, "effect_train", family="box_break", diverging=True,
                      title=f"{SYMBOL}: pips beyond the break level at t0+H by weekday")

# %% [markdown]
# <hr class="blue">
#
# ## 5. All slots in one table
#
# Every test: training effect vs evidence, coloured by verdict. Most of the
# cloud is grey: that is what a search over thousands of cells looks like.

# %%
plots.tests_overview(sc.tests, cfg.fdr)

# %% [markdown]
# The most consistent slots: passing verdicts first (confirmed before holds
# direction), then the most training years with the same sign, then q.

# %%
top_slots(sc.tests, 20)

# %% [markdown]
# The verdict counts per family:

# %%
sc.tests.group_by("family", "verdict").len().sort("family", "verdict")

# %% [markdown]
# **Placebo.** Each slot's outcomes moved to random other days, then the
# continuation tests rerun. The p-values should be roughly flat and almost
# nothing should pass. The real scan should have clearly more small p-values
# and passes than that. (Drift and box follow-through don't use the pre
# window, so shuffling days doesn't remove them; for those the holdout and
# years are the check.)

# %%
placebo = sc.placebo(seed=1)
cont, cont_pb = (t.filter(pl.col("family") == "continuation") for t in (sc.tests, placebo))
print("passes, real:", cont["verdict"].is_in(["confirmed", "holds direction", "fails holdout"]).sum(),
      "· placebo:", cont_pb["verdict"].is_in(["confirmed", "holds direction", "fails holdout"]).sum())
plots.p_histogram(cont.filter(pl.col("p_train").is_not_nan()), cont_pb.filter(pl.col("p_train").is_not_nan()))

# %% [markdown]
# <hr class="blue">
#
# ## 6. Drill-down: the best slot through the n01 study
#
# Pick a slot from the table (by default the top one, or the busiest slot if
# nothing passed) and run the full event study there with the same holdout. The
# n01 q-values don't know about the search above, so treat this as a closer look
# at a candidate, and judge it by the holdout and the years.

# %%
from fxtlab.apps.research.manual_studies.p01_breakouts.config import BreakoutConfig
from fxtlab.apps.research.manual_studies.p01_breakouts.study import study_from_bars

best = top_slots(sc.tests, 1, verdicts=("confirmed", "holds direction"))
if best.height:
    SLOT = best["slot_label"][0]
else:
    SLOT = (sc.slots.filter((pl.col("symbol") == SYMBOL) & (pl.col("weekday") == "all") & (pl.col("split") == "train"))
            .sort("expansion_med", descending=True)["slot_label"][0])
print("drill-down slot:", SLOT)

dcfg = BreakoutConfig(symbols=(SYMBOL,), cross_symbols=(), open=f"{cfg.tz} {SLOT}", years=cfg.years,
                      holdout_from=sc.holdout_from, pre_windows=(30, cfg.pre_minutes, 120),
                      box_minutes=cfg.pre_minutes)
st = study_from_bars({SYMBOL: bars[SYMBOL]}, dcfg)
plots.mean_paths(st, cfg.pre_minutes, SYMBOL)

# %%
plots.conditional_heatmap(st.conditional, SYMBOL, cfg.pre_minutes, split="train")

# %%
plots.conditional_heatmap(st.conditional, SYMBOL, cfg.pre_minutes, split="test")

# %%
for line in st.conclusions():
    print("-", line)

# %% [markdown]
# <hr class="blue">
#
# ## 7. Conclusions
#
# A first reading under fixed rules:

# %%
for line in sc.conclusions():
    print("-", line)

# %% [markdown]
# ### How to read the results
#
# Go through these in order. A slot is worth trading research only if it gets through all of them.
#
# 1. **Is the scan above noise?** The continuation passes should clearly
#    outnumber the placebo's, and the real p-value histogram should pile up
#    near 0 where the placebo's is flat. If not, the passes you see are
#    likely the expected false discoveries.
# 2. **Did it pass BH and the holdout?** Only *confirmed* is evidence. *Holds
#    direction* is a lead to re-check when more data arrives. *Fails holdout*
#    is a training-period fluke: ignore it, however small its q.
# 3. **Is it in most years?** `years_same_sign` of 0.8 or more is solid; around 0.5 means one or
#    two big years carry it.
# 4. **Do neighbours agree?** A real time-of-day effect usually spans a few
#    adjacent slots (their windows overlap, so they move together) and sits at a
#    known event (a session open, a fix, a data release). A lone slot in a
#    quiet part of the day deserves suspicion.
# 5. **Weekday cells are thin.** A single weekday has ~1/5 of the days, so its
#    effects are noisier and it is one of six cells per slot in the search. Trust
#    an "all days" pass more than a single-weekday pass, unless the weekday has a
#    known reason (e.g. Friday US payrolls at 13:30 London).
# 6. **Is it big enough to trade?** `covers_spread` compares the move per
#    trade with the spread at t0. Effects of a pip or two on a pair with a 2–3 pip
#    spread at that hour are not tradable, however significant.
# 7. **Does it hold on other pairs?** Rerun with related pairs (GBPJPY with
#    EURJPY, GBPUSD). A pattern in one pair only is weaker than one shared by its siblings.
# 8. **Then the deep dive:** section 6, then a proper backtest.
#
# **Caveats.** Adjacent slots overlap (a 60-minute window at 15-minute steps
# shares 45 minutes with its neighbour), and drift/continuation at the same slot
# share days, so the tests are positively correlated. BH still controls the
# false discovery rate under that kind of dependence, but the passes come in
# clusters: count clusters, not cells. Times are wall-clock in `tz`, so events
# fixed in another zone (US data at 08:30 New York) move by an hour against London
# for a few weeks a year when the DST dates differ.

# %% [markdown]
# Save the result (tables, `summary.json`, `brief.md`) under its config hash, next to the n01 results:

# %%
res = sc.results()
out = res.save(PROJECT.paths().ensure().data.dir("results"))
print(out)
print(res.brief()[:2500])

# %%
