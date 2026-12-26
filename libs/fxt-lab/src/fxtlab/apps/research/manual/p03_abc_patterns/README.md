---
project: manual/p03_abc_patterns
status: started
data: runs/manual/p03_abc_patterns/
---

# manual/p03_abc_patterns

**Question:** after a basic A-B-C correction completes, does price resume the prior direction more
than it does after an ordinary swing pivot of the same kind?

**Method:**

1. Zigzag pivots (`manual.common.pivots.zigzag`). The threshold sets the wave degree: a small
   threshold finds small ABCs, a large one finds big ones.
2. `abc.find_abc`: every four consecutive pivots where B retraces 38.2–88.6% of A, C is 61.8–161.8%
   of A and ends beyond A. Scored by closeness to B = 0.5/0.618 and C = 1.0/1.618 of A.
3. From each pattern's `confirm_idx` (when p3 became known), forward moves in the expected direction
   with `manual.common.outcomes.forward_moves`, in ATR units.
4. Control: forward moves from every other confirmed pivot of the same kind (all swing lows for down
   ABCs), and from random bars.

**Hypothesis / expected result:** if the shape means anything, ABC completions beat the plain
swing-pivot control, and high-score patterns beat low-score ones. Expect the edge, if any, to be small
and threshold-dependent.

**Watch out for:** pattern counts are subjective; the rules here fix one version. Entering at p3
instead of at its confirmation is the classic look-ahead in pattern backtests. Many rule variants
tried means many trials; record them.

## Run

```bash
pixi run -e notebook marimo edit src/fxtlab/apps/research/manual/p03_abc_patterns/notebooks/n01_abc_patterns.marimo.py
```

## Next

- Pool across pairs/years and thresholds; score buckets vs control.
- Flats and expanded flats (B ≥ 0.9 A) as separate shapes.
- An ABC sampler in `fxtlab.research` (events at `confirm_idx`), labelled with triple barrier.

## Log

- 2026-11-30: created.
