---
project: manual_studies/p01_breakouts
status: started
data: runs/manual_studies/p01_breakouts/data/results/<config-hash>/
---

# manual_studies/p01_breakouts

**Question:** at a session open (London 08:00 local by default), does what price did before the
open say anything about what it does after, reliably enough to trade once the spread is paid?
This is the systematic version of the London breakout idea in `ideas.md`.

**Design** (one row per pair and local trading day):

- **Event:** t0 = a wall-clock time in a time zone (`OPENS` presets or `"Area/City HH:MM"`), so DST
  is handled by the zone. Entry = the open of the 1-minute bar at t0. Days without a bar at t0
  or with gaps (< 80% of minutes) in a window are dropped and counted.
- **Pre-window** (bars before t0) for w in 30/60/120 min: return, range, realized vol and position
  in range, in units of ATR (mean daily range of the previous 14 days). The box = high/low of the
  last 60 min. Cross pairs (default EURJPY, USDJPY) add their own pre returns and ranges.
- **Post-window** (from t0), in pips: forward returns at 5/15/30/60/120/240 min, MFE/MAE, minutes
  to ±10/20/30/50 pips and which side was touched first, box break side/time/follow-through.
- **Hypotheses:** continuation P(post sign = pre sign) by window, strength tercile and horizon;
  rank correlations pre vs post and leg vs next leg; first touch in the pre direction; box-break
  follow-through; "follow the pre move" mean pips; a logistic model (own vs own + cross features).
- **Rigor:** last ~30% of years held out (strength cut points and models fitted on training years
  only); p-values from a shuffled-date null; Benjamini–Hochberg q over the whole table; share of
  training years with the same sign; results per pair; spread costs; a placebo run of the whole
  pipeline on shuffled dates (`study.shuffled_dates`).

Verdicts per hypothesis: **confirmed** (BH q ≤ 0.10 on train, same sign on holdout with p < 0.10),
**holds direction** (same sign on holdout but weak), **fails holdout**, **not significant**.
`covers_spread` says whether a trading effect is bigger than the mean spread on both splits.

## Code

```python
from fxtlab.apps.research.manual_studies.p01_breakouts.config import BreakoutConfig
from fxtlab.apps.research.manual_studies.p01_breakouts.study import run_study
from fxtlake.services import get_lake

cfg = BreakoutConfig(symbols=("GBPJPY",), cross_symbols=("EURJPY", "USDJPY"), open="london")
st = run_study(get_lake(), cfg)       # events, every table, the tests
st.tests                              # one row per hypothesis
print("\n".join(st.conclusions()))    # rule-based reading
st.results().save(dir)                # summary.json + brief.md + parquet tables, folder = cfg.hash
```

Batch runs go through the CLI (or a loop over configs): each (symbol, open) is its own study and folder.

```bash
pixi run research manual_studies p01_breakouts run -s GBPJPY -s EURUSD -o london -o new_york
pixi run research manual_studies p01_breakouts run -s GBPJPY -o "Europe/London 07:00" --years 2016-2024
pixi run research manual_studies p01_breakouts show
pixi run research manual_studies p01_breakouts brief <hash>
```

`brief.md` is the compact digest of a result (config, headline numbers, the top tests). It's
what a comparison across many runs, or an LLM asked for a second reading, would read.

## Time-of-day scan (n02)

`scan.py` + `notebooks/n02_time_scan.ju.py` answer the question before n01: which times of day
are worth a study? Every slot (every 15 min by default, wall-clock in `tz`) is a candidate open,
for all days and for each weekday. Per (day, slot): pre/post return and range, MFE/MAE, the
first break of the pre box and the pips beyond the level at t0 + H, ATR, spread.

- **Activity** (descriptive): median post range in pips and ATR, expansion (post range / pre
  range), P(range ≥ `big_pips`), break rate. Shows where moves start.
- **Tests** per pair x weekday x slot: *drift* (mean post move ≠ 0), *continuation* (post sign
  agrees with pre sign more or less than chance), *box_break* (mean follow-through after a break).
  ~1,700 tests per pair at 15-min slots; normal-approximation p-values, BH over the whole table
  (default q ≤ 0.05), holdout, years with the same sign, spread check, verdicts as in n01.
- **Placebo**: outcomes shuffled across days within each slot. It only nulls continuation (drift
  and follow-through are properties of the slot alone), so it's the calibration check for those.
- **Drill-down**: the notebook runs the best slot through the n01 study with the same holdout.
  n01's q-values don't include the scan's search, so judge it by holdout and years.

The notebook ends with a step-by-step guide to reading the results (noise floor, BH + holdout,
years, neighbouring slots, thin weekday cells, spread, other pairs).

```bash
pixi run research manual_studies p01_breakouts scan -s GBPJPY -s EURJPY --tz Europe/London --step 15
```

## Notebook: jupytext + JupyterLab

`notebooks/n01_breakouts.ju.py` is a jupytext **percent** notebook: plain Python with `# %%`
cell markers, so it diffs cleanly in git. Its header pairs it with `n01_breakouts.ipynb` (the
`formats: ipynb,.ju.py:percent` line). `*.ipynb` is git-ignored, so the `.ju.py` is the
versioned copy and the `.ipynb` holds your outputs locally.

1. `pixi run lab` (jupytext is in the `notebook` env and ships its JupyterLab extension).
2. In the file browser, right-click `n01_breakouts.ju.py` → **Open With → Jupytext Notebook**.
   It opens as a normal notebook.
3. The first save writes `n01_breakouts.ipynb` next to it. From then on each save updates
   both files; opening either one loads the inputs from the `.ju.py` and the outputs from the
   `.ipynb`. Edit freely in Lab or in an editor; jupytext keeps them in sync.
4. Command line equivalents: `jupytext --sync notebooks/n01_breakouts.ju.py` (create/refresh
   the pair), `jupytext --to ipynb ...` (one-off conversion).
5. To pair any other notebook: Command Palette (Ctrl+Shift+C) → "Pair Notebook with percent
   Script", or add the same `formats:` line to its header.

Optional: to make `.py` files open as notebooks on double click, set Settings → Settings Editor →
Document Manager → default viewers `{"python": "Jupytext Notebook"}`.

The notebook flows: setup (the only cell to edit) → what is tested → the events → results
(paths, conditional probabilities, persistence, hit rates, box breaks, costs, model) → all
hypotheses (BH, holdout, placebo) → conclusions and the saved result.

## Watch out for

- **Correlated tests.** All hypotheses for a pair share the same days, so one lucky stretch of
  years lifts many cells at once. That's why the holdout and year columns matter more than the
  count of small p-values; the placebo histogram shows what noise looks like on the same data.
- The box break side follows the pre direction partly by construction (t0 sits near the edge
  the pre move went toward), so that link is shown but not tested.
- "Enter on box break" and leg-to-leg correlations don't use the pre-window, so the
  shuffled-date placebo can't null them (`uses_pre = False` in the tests table). They test the
  open's own behaviour (momentum after a break, mean reversion of the first leg).
- Permutation p-values bottom out at 1 / (n_shuffles + 1): raise `n_shuffles` for many configs.
- The spread is the t0 bar's mean spread, i.e. one round trip at mid ± half spread. No slippage.
  At the open the spread is often wider than average; check `spread_pips` per pair.
- Weekly FX volume drops around holidays; those days are kept unless a bar is missing.

## Next

- Run GBPJPY, EURJPY, GBPUSD, EURUSD at london, frankfurt and new_york; compare `brief.md`s.
- DXY / currency strength as a cross feature from `manual.common.strength` once built at 1MIN.
- A batch protocol: a TOML list of configs → one results folder each → a comparison table
  (pairs × opens × hypotheses), then an optional LLM review of the briefs.
- If an effect is confirmed: a proper backtest through `fxtlab.research` (triple barrier, costs).

## Log

- 2026-12-01: created; event table, analyses, tests table, placebo, StudyResults, CLI, n01 notebook.
- 2026-12-02: time-of-day scan (`scan.py`, `scan` CLI command, n02 notebook with a reading guide).
