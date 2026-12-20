---
project: manual/p04_currency_strength
status: started
data: runs/manual/common/data/strength/ (indices, shared by the group), runs/manual/p04_currency_strength/
---

# manual/p04_currency_strength

**Question:** can the "currency index" read that discretionary traders do on charts be computed
mechanically from our own pair data, and later, does it carry any edge? The read:

1. Find currencies whose index is clearly trending.
2. Look at that currency's pairs to see which counter currencies are driving the move.
3. If one counter is clearly weak while the target is strong, and the strong/weak pair is moving
   the same way, flag the pair.

This first step only builds the indices and the tools to look at them (steps 1–2 and a
snapshot of step 3). There's no test of an edge yet.

**Method (indices):**

- Each currency has an unobserved log value `v`; a pair's log price is `v_base − v_quote`. So each
  bar's pair log returns satisfy `r_XY = s_X − s_Y`. With 8 currencies, 28 pairs pin down 7 free
  strengths. Per bar: least squares with `Σ s = 0` (`manual.common.strength.strength_returns`).
- On a full set of pairs that is `s_X = (1/8) Σ_Y r_XY`: the currency against an equal-weighted
  basket of all 8. `basket="others"` (default) rescales by 8/7: against the equal-weighted
  basket of the other 7, the reading closest to a chart "EUR index".
- With missing pairs, the least-squares solution on the pairs present (same definition). A
  currency needs `min_pairs` (5) usable pairs or its value is missing. A pair with no bar keeps
  its last close for `max_fill` (3) bars.
- `fit_rms_bp` per bar: how far the pairs are from fitting exactly. It's small for consistent
  mid prices, so it works as a data check.
- `levels`: 100 × exp(cumulative). Rebase to the window you look at; the level itself means nothing.
- Weighted, DXY-style indices (`weighted_returns`): one currency against fixed counter weights.
  The ICE dollar index weights are EUR 57.6, JPY 13.6, GBP 11.9, CAD 9.1, SEK 4.2, CHF 3.6 (%).
  **USDSEK isn't in the 28 pairs**, so the proxy drops SEK and scales the rest up.
- `contributions`: the target's move against each counter over a window (who's driving).
- `pair_legs`: a pair's return split into `s_base`, `−s_quote` and a residual; `leg_share`: the trailing-window
  share of the pair's move that came from one side, in [0, 1].
- `trend_z`: the index change over h bars ÷ (its rolling vol × √h), causal; the same scaling as `ret_{h}_z`.

**Storage:** `runs/manual/common/data/strength/config=<hash>/source=…/market=…/interval=…/year=…/strength-<year>.parquet`,
with a `config.json` per hash. The hash covers currencies, interval, price column, basket,
`max_fill`, `min_pairs` (type id `manual/strength@1`). A year's first bar uses the previous
year's closes when they're in the lake.

**Watch out for:**

- A strength value is at the bar's **close** (`time` is the bar open, as for the pair bars).
- Strengths are relative: all eight sum to zero, so "everything is weak" can't happen; one
  currency rising pushes the rest down a little.
- Only ~7 independent moves for 28 pairs: a JPY move shows up in seven pairs at once.
  Any later test needs per-currency position caps and cross-pair overlap in its statistics.
- Pairs whose spread is large (minor crosses) look as good as majors in the index but cost much
  more to trade.

**In the lake:** the settled version of these indices is the custom series `fxew8`
(`fxtlake.custom`, files in `lake/custom/series=fxew8`, `pixi run custom build fxew8 -y ALL`): same
least squares and defaults, solved on prices instead of returns so levels don't drift, with 1HOUR
OHLC. Use that from other projects (`load_series(lake, "fxew8")`); this project's `StrengthConfig`
stays for trying other settings.

## Run

```bash
pixi run research manual p04_currency_strength build                        # 1HOUR, every year in the lake
pixi run research manual p04_currency_strength build --interval 1MIN --years 2024
pixi run research manual p04_currency_strength show
pixi run -e notebook marimo edit src/fxtlab/apps/research/manual/p04_currency_strength/notebooks/n01_strength_indices.marimo.py
pixi run -e notebook marimo edit src/fxtlab/apps/research/manual/p04_currency_strength/notebooks/n02_drivers.marimo.py
```

- **n01:** all eight indices, the DXY proxy, a one-window driver chart, a snapshot of the strong/weak setup, data checks.
- **n02:** one currency over a chosen span of years with a sliding `window`: its move against each counter
  in the window, a heatmap of how those shares change day by day, and for one of its pairs both
  indices, the price, each side's cumulative contribution (`pair_legs`) and the rolling share of the
  pair's move that came from the other currency (`leg_share`).

## Next

- Look at fit_rms and coverage on real data; check a few days against TradingView's indices
  (e.g. the dollar index vs the DXY proxy).
- Optional: download USDSEK to reproduce DXY exactly.
- Index candles (OHLC) for charting: build at 1MIN and aggregate minute closes to 1HOUR/4h candles.
- Turn step 3 into events (index trend + spread + pair confirmation, all causal) and check
  forward moves against a random control (`manual.common.outcomes`), then a sampler in
  `fxtlab.research` with triple-barrier labels.
- Alternative: the currency as the target (strongest vs weakest basket), from the TODO.

## Log

- 2026-11-30: created; least-squares indices, storage in the group scope, CLI, n01 notebook.
- 2026-11-30: n02 drivers notebook (sliding window, driver heatmap, pair legs); `pair_legs`, `leg_share`.
- 2026-12-15: `fxew8` added to the main lake (`fxtlake.custom`).
