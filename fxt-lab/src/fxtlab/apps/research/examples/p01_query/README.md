---
project: examples/p01_query
status: example
data: runs/examples/p01_query/
---

# examples/p01_query

**Question:** how do you get data out of the lake?

**What it shows:** `fxtlake.services.get_lake()` → pick a selection from what actually exists in the
lake (source → market → symbol(s) → interval → year(s) → layer) → a polars `LazyFrame` →
summary statistics, the first rows, and a plot.

## Run

```bash
pixi run research examples p01_query tree                                  # what's in the lake
pixi run research examples p01_query query -i EURJPY -t 1HOUR -y 2024      # first 1000 rows
pixi run research examples p01_query query -i EURJPY,USDJPY -t 1MIN -y 2023-2024 -n 0
pixi run research examples p01_query query                                 # prompts for anything missing
pixi run -e notebook marimo edit src/fxtlab/apps/research/examples/p01_query/notebooks/n01_query.marimo.py
```

Options match `fxtlake.apps.ingest` (`-b -m -i -t -y`, plus `--auto`), with `-l/--layer` (auto-picked:
TICK lives in `raw`, bars in `derived`) and `-n/--limit` (default 1000, `0` = no limit). A missing
value is auto-picked when the lake has only one choice, otherwise prompted for.

## Code

- `cli.py`: `query` and `tree` commands
- `notebooks/n01_query.marimo.py`: the same selection as cascading pickers, plus a plotly chart
- shared with the other examples: `examples/common/lake.py` (`choices`, `LakeSelection`, `summary`, `describe_columns`)

## Log

- 2026-11-28: created.
