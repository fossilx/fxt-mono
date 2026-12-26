---
project: trade_manager/p01_rule_baselines
status: started
results: runs/trade_manager/p01_rule_baselines/results/<config-hash>/   (committable; outside data/)
---

# trade_manager/p01_rule_baselines

**Question:** on simple, well-known entries, how much does the way a trade is managed change the
result? If fixed targets, trailing stops, breakeven and partial closes all land in the same place,
a learned (RL) manager has little room to do better. If they spread out, there's something to learn.

This is steps 1–3 of the trade-manager spec (`claude/2026-12-07-trade-manager-spec.md`): the
proposal contract, the broker simulator and the rule policies, before any environment or agent.

**Design:**

- **Proposals:** Donchian channel breakout on hourly mid bars (`fxtlab.manager.sources.donchian`):
  close above the previous 20 bars' high = long, below their low = short, first close beyond the
  channel only. Initial stop 2 ATR. No take-profit.
- **Control:** random proposals at the same rate per pair, random side, same stop rule, several
  seeds (`sources.random_entry`). On a pair with a trend, random entries on the trend's side can
  profit, so the brief reports random results per side.
- **Execution** (`fxtlab.manager.broker`): bid/ask fills on 1MIN bars, slippage on market fills,
  stops and trailing stops between decisions, gap fills at the open, stop beats take-profit in
  the same minute, flat before the weekend (Friday 20:00 UTC). Decisions once an hour.
- **Policies** (`fxtlab.manager.policies`): `fixed[2R]`, the v3 barrier `fixed[1R,48b]`,
  `trail_only[mid]`, `trail_only[wide]`, `breakeven_trail`, `partial_trail`, `time_decay`.
- **Years:** every year with 1MIN bars except the lockbox (2024).
- **Sides:** `sides="long"` / `"short"` (CLI `--side`) restricts real and random proposals to one
  side, so each side can be studied on its own; the random control is then one-sided at the same
  rate, which puts a pair's drift into the control too.
- **Weekends:** by default every position is closed at the first bar after Friday 20:00 UTC. `--hold-weekend`
  (broker `flat_on_weekend=False`) keeps positions open: a stop gapped through at Sunday's open fills at that
  open, and `max_hold_bars` defaults to 600 decision periods instead of 120. Each episode records `weekends`
  (how many it was open over). Overnight swap isn't charged. The same source config with and without
  `--hold-weekend` produces the same proposals, so the two runs can be compared trade by trade.
- **Data:** `data="synthetic"` (CLI `--synthetic`) runs on random walks instead of the lake. It's in
  the config hash, so a synthetic run never overwrites a real one.

## Code

```python
from fxtlake.services import get_lake
from fxtlab.apps.research.trade_manager.common import results_dir
from fxtlab.apps.research.trade_manager.p01_rule_baselines import PROJECT
from fxtlab.apps.research.trade_manager.p01_rule_baselines.config import BaselineConfig
from fxtlab.apps.research.trade_manager.p01_rule_baselines.study import run_study

cfg = BaselineConfig(symbols=("EURJPY", "USDJPY"))
res = run_study(get_lake(), cfg)
res.summary()            # policy x kind (real / random)
res.vs_random()          # real vs each random seed
res.by("year")           # consistency
print("\n".join(res.conclusions()))
res.save(results_dir(PROJECT))      # runs/trade_manager/p01_rule_baselines/results/<hash>/
```

```bash
pixi run research trade_manager p01_rule_baselines run -s EURJPY -s USDJPY
pixi run research trade_manager p01_rule_baselines run -s GBPJPY --channel 55 --years 2016-2023
pixi run research trade_manager p01_rule_baselines show
pixi run research trade_manager p01_rule_baselines brief <hash>
```

## Results

Each saved study is one folder named by the config hash:
`runs/trade_manager/p01_rule_baselines/results/<hash>/`.

| file | size | notes |
|---|---|---|
| `config.json` | tiny | the full config; `BaselineResults.load(folder)` rebuilds everything from the folder |
| `summary.json` | tiny | hash, date, label, years, proposal count, conclusions |
| `brief.md` | small | readable summary: conclusions, summary table, real vs random |
| `proposals.parquet`, `episodes.parquet`, `fills.parquet` | large | one row per proposal / per (proposal, policy) / per fill |

`runs/**/data/` is git-ignored, but `results/` isn't, so results can be committed. Episodes and
fills grow with pairs × years × policies × (1 + random seeds); if they get too big for the repo,
ignore them and keep the text files, e.g. in `.gitignore`:

```
runs/**/results/**/*.parquet
```

## Notebook: jupytext + JupyterLab

`notebooks/n01_rule_baselines.ju.py` is a jupytext percent notebook (same setup as
`manual_studies/p01_breakouts`): `pixi run lab`, right-click the file → **Open With → Jupytext
Notebook**. The first save writes the paired `.ipynb` (git-ignored) next to it.

Set `data="synthetic"` in the setup cell to run it on a random walk without the lake: every
policy should then lose about the spread, and the real and random rows should look alike.

The notebook flows: setup → what is tested → proposals → results (summary, real vs random,
distributions, equity, years, exits) → single trades replayed → conclusions and the saved result.

## Watch out for

- **Overlapping trades.** Trades on one pair overlap in time; `t_naive` treats them as independent.
- **Choosing the best policy is a selection.** Seven policies, one winner: check years and pairs.
- **Decision granularity.** Rules like "+1R → breakeven" act at the next hourly decision, not the
  moment +1R prints, the same granularity an agent will have.
- **Bar ambiguity.** Inside one minute the order of high and low is unknown; the stop wins ties.
- **No position cap.** Every proposal is its own trade, as in the v3 backtest.
- **ATR jumps on Mondays.** The first hourly bar after the weekend includes the gap in its true range.

## Next

- Run the 28 pairs (one pooled study, or per pair and compare `brief.md`s).
- A second source of the opposite kind (mean reversion), to see if the best management differs.
- If the policies spread out: the gymnasium environment (spec step 4) wrapping the same broker,
  with a check that rule policies give identical results through it.

## Log

- 2026-12-07: created; `fxtlab.manager` (contract, market, broker, policies, metrics, sources), study, CLI, n01 notebook.
- 2026-12-07: results moved from `data/results/` to `results/` under the project's run folder (committable).
- 2026-12-07: first real run, EURJPY 2013–2023 (`55f8f943a624`, made before `data` was hashed): best policy
  breakeven_trail +0.016 R per trade (week-clustered t 0.8); entries add ~0.03 R over random, mostly longs;
  policy differences about the same on random entries; hindsight best policy per trade ≈ +0.7 R.
- 2026-12-07: config gains `data` (lake / synthetic) and `sides` (both / long / short); both are hashed, so the
  default config's hash changed (rerun to get the new folder). Next: p02_policy_bandit.
- 2026-12-07: six pairs run (per pair + pooled `7ae4f1c9538f`): no pair profitable after costs; management
  differences ~0.02 R; costs 0.03–0.08 R; entry edge only on the yen pairs, in each pair's long-run direction.
- 2026-12-08: Donchian `interval` (1HOUR / 4HOUR, with `BrokerConfig.atr_hours`), `trend_filter` (with /
  against a trend state on 1HOUR / 4HOUR / 1DAY; the random control is filtered the same way, at a matched
  rate), CLI `--interval`, `--trend-filter`, `--trend-tf`, `-p/--policy`. The "profitable on random" warning
  is replaced by a per-side report (random entries on a trending pair's side can profit).
- 2026-12-08: `--hold-weekend` / `--max-hold`; episodes record `weekends`; the brief reports weekend-held trades.
