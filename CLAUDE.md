# fxt monorepo

Independent projects in one repo. Each Python project is its own pixi project
with its own environment; run commands from inside the project's folder.

| folder        | what                                   | package    |
|---------------|----------------------------------------|------------|
| `fxt-lake/`   | data lake: ingest, derive, read        | `fxtlake`  |
| `fxt/`        | ML research + trade management         | `fxt`      |
| `fxt-journal/`| gui app for training/strat dev         |            |



## Dependency rules

- `fxt-lake` depends on nothing else in this repo. Never import `fxt` from `fxtlake`.
- `fxt` depends on `fxt-lake` (editable path dependency in `fxt/pixi.toml`).
- New lake code goes in `fxtlake` only if it makes sense without `fxt`
  (raw data, bars, custom series, metadata). Anything with research choices
  (features, events, labels, weights) goes in `fxt`.

- `fxt-journal` might depend on `fxtlake` in the future



## Running things

```bash
cd fxt-lake && pixi run test      # or: pixi run --manifest-path fxt-lake/pixi.toml test
cd fxt && pixi run test
```

`pixi run test-all` includes slow tests that read the real lake.

## The lake's data

Lives in `fxt-lake/data/` (gitignored), found through the `FXTLAKE_DATA` env var,
which every project sets in its `pixi.toml` `[activation.env]`. Never hard-code
the path.
