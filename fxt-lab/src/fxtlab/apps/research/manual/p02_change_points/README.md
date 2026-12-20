---
project: manual/p02_change_points
status: started
data: runs/manual/p02_change_points/
---

# manual/p02_change_points

**Question:** can a causal change point detector flag trend or volatility regime changes soon
enough after they happen to be useful, and does the regime it reports say anything about the next
bars?

**Method:**

1. Hourly log returns from the lake (`manual.common.bars.load_bars`).
2. Online: `changepoints.bocpd` (Bayesian online change point detection, Normal-Gamma model, constant
   hazard). A change is detected when the most likely run length collapses (`online_changes`).
3. Offline yardstick: `changepoints.binseg` on returns (`meanvar`: volatility/mean regimes) and on log
   price (`linear`: piecewise trends). These look ahead and are only for labelling history.
4. Match each offline break with the first online detection after it: hit rate, false alarms, lag.

**Hypothesis / expected result:** BOCPD finds most volatility breaks within a day or so on 1HOUR bars;
trend breaks (mean changes) are much weaker in returns and will mostly be missed or found late.
Volatility regimes are the more likely source of something usable (e.g. sizing, or switching CUSUM `h`).

**Watch out for:** any number computed from `binseg` breaks at the break bar is look-ahead. Only
`detect_t` from the online method is usable at the time.

No new dependencies: both methods are plain numpy. `ruptures` (PELT, kernel costs) would be a
reasonable addition later for the offline side.

## Run

```bash
pixi run -e notebook marimo edit src/fxtlab/apps/research/manual/p02_change_points/notebooks/n01_change_points.marimo.py
```

## Next

- Hit rate / lag table across pairs and years, and a hazard sweep.
- Volatility regime from BOCPD as a feature or a sizer input in `fxtlab.research`.
- Change points on the zigzag leg series (from p01/p03) rather than raw returns.

## Log

- 2026-11-30: created.
