---
project: examples/p02_cusum
status: example
data: runs/examples/p02_cusum/
---

# examples/p02_cusum

**Question:** how does the CUSUM sampler decide when an event happens?

**What it shows:** lake bars (via `get_lake()`, same pickers as p01) → `preview(CusumSampler(h=…), bars=…)`
→ the events table. The notebook plots price with the events, the running sums S⁺/S⁻ crossing ±h, and each
bar's z, then sweeps `h` to show the trade-off between event count and move size.

## Run

```bash
pixi run -e notebook marimo edit src/fxtlab/apps/research/examples/p02_cusum/notebooks/n01_cusum.marimo.py
```

No CLI: everything happens in the notebook.

## Code

- `notebooks/n01_cusum.marimo.py`
- library: `fxtlab.research.components.samplers` (`CusumSampler`, `cusum_trace` for the per-bar sums),
  `fxtlab.research.core.preview`, `fxtlab.research.plots.cusum_figure`
- shared with the other examples: `examples/common/lake.py`

## Next

`p03_components`: every component, including labeling these events (`labeler/triple_barrier@1`).

## Log

- 2026-11-28: created.
