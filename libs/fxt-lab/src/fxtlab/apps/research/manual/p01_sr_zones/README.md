---
project: manual/p01_sr_zones
status: started
data: runs/manual/p01_sr_zones/
---

# manual/p01_sr_zones

**Question:** when price returns to a support/resistance zone built from earlier swing pivots,
does it turn back more often than it does at a random level of the same width?

**Method:**

1. Swing pivots with `manual.common.pivots.zigzag` (percent or ATR threshold). Each pivot carries
   the bar where it became known; zones at bar `i` use only pivots confirmed by `i`.
2. `sr.zones_at`: sort pivot prices, merge while within `width` (e.g. 0.5 x ATR) of the cluster
   mean and no wider than `max_width`, keep clusters with at least 2 touches, score by
   recency-weighted touch count. `lookback` uses only pivots from the last N bars: without it,
   every pivot in the selection forms zones, which is why loading many years looked worse.
3. `sr.zone_tests`: from the next bar on, the first entry into each zone. `held` if price then closes
   `react` x ATR beyond the side it came from, `broke` if it closes `react` x ATR through.
4. Same test on `sr.random_zones` (same count and widths, random prices in the recent range).

**Hypothesis / expected result:** zones hold more often than random levels, and higher-score zones
more than low-score ones. If held rates match the random control, chart S/R is not adding anything
at this threshold and horizon.

**Watch out for:** a pivot drawn at its peak is not known until price reversed by the threshold;
using it earlier inflates every result. Fix the zigzag threshold, `width` and `react` before
looking at the years you report.

5. `sr.walk_forward`: the tests pooled over many `as_of` points; n01 compares lookbacks this way.
6. Multi-timeframe (`mtf.py`, n02): the same zones from 4h / daily / weekly candles (resampled from
   the base bars for now), each with its own ATR, a weight per timeframe and a confluence count.
   Higher-timeframe pivots count only once their confirming candle has closed.

## Run

```bash
pixi run -e notebook marimo edit src/fxtlab/apps/research/manual/p01_sr_zones/notebooks/n01_sr_zones.marimo.py
pixi run -e notebook marimo edit src/fxtlab/apps/research/manual/p01_sr_zones/notebooks/n02_multi_timeframe.marimo.py
```

Defaults are placeholders: choose `lookback`, `width`, `max_width` and the timeframe weights on early
years across several pairs, then check them on later years.

## Next

- Pool the walk-forward across pairs and years.
- Swap resampled candles for lake bars at 4h / 1d / 1w once those are generated (check the daily close
  time matches `day_offset`).
- Round-number levels as a second control.
- If zones beat the control: a sampler that fires on zone tests, labelled with triple barrier in `fxtlab.research`.

## Log

- 2026-11-30: created.
- 2026-11-30: lookback / max width / chart window in n01, lookback comparison; n02 multi-timeframe zones.
