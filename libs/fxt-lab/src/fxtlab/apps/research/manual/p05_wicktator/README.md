---
project: manual/p05_wicktator
status: tested (no edge found); trainer built
results: runs/manual/p05_wicktator/results/<config-hash>/   (committable; counts and statistics only)
input: the channel export (tg-archive zip), parsed into runs/manual/p05_wicktator/data/export/ (private, git-ignored)
---

# manual/p05_wicktator

**Question:** do the calls of the "wicktator" Telegram channel carry an edge? If they do, the
method is worth learning (a trainer is the next step). If they don't, the channel's track
record is the only thing that made it look good.

## The channel (export of Jul 2021 – Feb 2022)

5,055 messages, one author. The method, from three course PDFs and the posts:

- **Index first.** Every Sunday, a bias per currency index: TradingView's `XXXWCU` baskets at
  first, CME futures (`6E1!`, `6J1!`, ...) and DXY later. Trade the strong currency against the weak one.
- **Levels:** horizontal "structure" zones, trendlines on wicks, daily 50 EMA, 4h 50 EMA, SMMA,
  Fibonacci, ABC corrections.
- **Entries:** risk (rejection of structure), safe (rejection + break of the correction
  trendline), riskiest (trendline break without a retest). Lower-timeframe "trendline hack"
  from a 50 EMA.
- **Stops and targets:** stop beyond the structure / correction; first target the next
  structure or the previous impulse's length. Stated risk 15–70 pips against 100–400 pips targets.
- **Management:** stop to breakeven at about +40 pips; partials up to each member; avoid Fridays;
  big moves held over the weekend.
- **Track record:** not kept. One explicit stop-out in seven months, a handful of "TP hit"
  messages, and pip tallies of winners. Nothing in the export can be used as evidence.

Extracted (`calls.py`, one row per TradingView idea code, timed at its first post):
**266 pair setups** (113 long, 153 short, 28 pairs) and **156 index calls**
(67 bullish, 75 bearish, 13 neutral; neutral calls aren't tested).

## Tests (pre-registered 2026-12-08, before any run on real data)

The calls fall in 2021–2022, years no other project has tested on, and far from the
2024 lockbox. One run with the defaults decides; everything else is secondary.

**Test 1, direction.** For every call, the log move of the instrument from the first hourly close
after the post to the first close at least 24h / 120h later, signed by the call. Pair setups use
the pair's mid closes; index calls use our own currency indices (`manual.common.strength`:
least squares on the 28 pairs, each currency against the other seven). Pooled as
`z` = signed move / (trailing 20-day hourly vol × √bars). Control: the same calls with sides
shuffled within each pair / currency (2,000 permutations), so each instrument keeps its long/short mix.

**Test 2, trades.** Each setup becomes at most one proposal:

- trigger: within 72h of the post, the first hourly close beyond the extreme of the previous 5
  hourly bars in the call's direction (a mechanical stand-in for "break of the correction");
  never triggered = no trade;
- initial stop: the swing low (long) / high (short) of the last 24 hourly bars (his "beyond the
  structure"), with the broker's floors (0.25 ATR, 10 bp);
- management, frozen: breakeven-then-trail (`breakeven_trail[1R,mid]`, primary) and a fixed 3R target;
  positions held over weekends, up to 600 hourly decisions;
- control: the same setups and trigger with a random side, 49 seeds.

**Primary criteria** (each needs estimate > 0 and p < 0.05):

| id | claim | estimate | p |
|---|---|---|---|
| D1 | pair setups move the called way over 120h | mean z | shuffled sides |
| I1 | index calls move the called way over 120h | mean z | shuffled sides |
| T1 | setups traded under breakeven-then-trail beat random sides | real − random net R per trade | seeds at or above real |

Reported but not primary: the 24h horizon, the 3R policy, longs vs shorts, the `post` trigger.

**Power.** About 266 trades: an edge under roughly 0.15 R per trade can't show (the brief prints
the exact figure). "Not supported" is weak evidence of no edge. "Supported" on one channel over
seven months is a reason to look further, not a system.

**Known gaps:** the trigger and stop only approximate his entries (no trendlines are drawn);
setups posted as conditional ("wait for rejection") are all treated as live; message times are
assumed UTC (tg-archive prints Telegram's UTC dates; `--tz-offset` if a check says otherwise);
the indices are not TradingView's WCU baskets (those include other currencies), but the CME
futures he switched to are USD pairs, which the pair test covers.

## Result (2026-12-08, `b13bc70e134e`): no edge

| | estimate | p | |
|---|---|---|---|
| D1 pair setups, 120h | mean z +0.053 (hit rate 53%) | 0.20 | not supported |
| I1 index calls, 120h | mean z +0.085 (hit rate 55%) | 0.19 | not supported |
| T1 breakeven-then-trail vs random sides | edge 0.000 R (real −0.070, random −0.069) | 0.54 | not supported |

- Both direction tests lean the called way at a week and are flat (pairs slightly negative) at a day.
- Secondary, not a finding: the fixed 3R target made +0.053 R per trade against −0.059 for random
  sides (edge +0.11 R, p 0.14), below what the sample can detect (~0.18 R). It fits his style
  (big targets, multi-day holds; breakeven-then-trail halves the holding time, 29h vs 71h).
  Untested lead: confirm only on new data (2025–26), never on these calls again.
- Longs and shorts alike in the real setups; random shorts lost more (the period's drift).
- Limit: the trigger and stop approximate his entries; his real levels are only in the chart images.

## Trainer

`notebooks/n02_trainer.marimo.py`: one week at a time. Friday 21:00 UTC is the cutoff: the eight
indices (and any pair) are charted up to it, you pick bullish / no view / bearish per currency
and lock it in; then the week is revealed: each index's move, your score and his (call × move in
volatility units; "no view" isn't scored), his index calls and pair setups posted that week, and
his charts (`import --media`). Answers go to a private journal (`data/trainer/journal.parquet`) and a
scorecard compares you and him on every answered week. Price is the judge, not his calls.

```bash
pixi run research manual p05_wicktator import ~/Downloads/wickvip-site.zip --media
pixi run -e notebook marimo run src/fxtlab/apps/research/manual/p05_wicktator/notebooks/n02_trainer.marimo.py    # as an app
pixi run -e notebook marimo edit src/fxtlab/apps/research/manual/p05_wicktator/notebooks/n02_trainer.marimo.py   # to change it
```

Logic in `trainer.py` (weeks, no-peek candles, outcomes, scoring, journal); the app only wires it up.

## Run

```bash
pixi run research manual p05_wicktator import ~/Downloads/wickvip-site.zip   # once
pixi run research manual p05_wicktator calls                                 # what was extracted
pixi run research manual p05_wicktator run                                   # the pre-registered run
pixi run research manual p05_wicktator run --trigger post                    # secondary
pixi run research manual p05_wicktator brief HASH
```

```python
from fxtlake.services import get_lake
from fxtlab.apps.research.manual.p05_wicktator import PROJECT, results_dir
from fxtlab.apps.research.manual.p05_wicktator.calls import index_calls, pair_setups
from fxtlab.apps.research.manual.p05_wicktator.config import WickConfig
from fxtlab.apps.research.manual.p05_wicktator.export import export_hash, load_export
from fxtlab.apps.research.manual.p05_wicktator.study import run_study

msgs = load_export(PROJECT.paths().data.dir("export"))
cfg  = WickConfig(export_hash=export_hash(msgs))
res  = run_study(get_lake(), cfg, pair_setups(msgs), index_calls(msgs))
res.direction(); res.vs_random(); res.by_side(); res.conclusions()
res.save(results_dir())
```

Notebook: `notebooks/n01_wicktator_calls.ju.py` (JupyterLab, jupytext percent).

## Next

- Trainer ideas: weeks outside his period (any week in the lake, scored on price alone); marking
  levels on the chart before locking in.
- The 3R lead: only on new data.

## Log

- 2026-12-08: created; export parser, call extraction, tests 1 and 2, pre-registration.
- 2026-12-08: pre-registered run `b13bc70e134e`: D1, I1, T1 not supported. Trainer (n02, `trainer.py`), `import --media`.
