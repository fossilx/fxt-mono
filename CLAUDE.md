# fxt monorepo

Independent projects in one repo. Each Python project is its own pixi project
with its own environment; run commands from inside the project's folder.

| folder        | what                                   | package    |
|---------------|----------------------------------------|------------|
| `fxt-lake/`   | data lake: ingest, derive, read        | `fxtlake`  |
| `fxt-lab/`    | ML research + trade management + experiments | `fxt`      |
| `fxt-journal/`| gui app for training/strat dev         |            |



## Dependency rules

- `fxt-lake` depends on nothing else in this repo. Never import `fxt` from `fxtlake`.
- `fxt-lab` depends on `fxt-lake` (editable path dependency in `fxt-lab/pixi.toml`).
- `fxt-journal` might depend on `fxt-lake` in the future

- New lake code goes in `fxtlake` only if it makes sense without `fxtlab`
  (raw data, bars, custom series, metadata). Anything with research choices
  (features, events, labels, weights) goes in `fxtlab`.





## Running things

```bash
cd fxt-lake && pixi run test      # or: pixi run --manifest-path fxt-lake/pixi.toml test
cd fxt-lab && pixi run test

#for the journal:
cd fxt-journal && pixi run app
```

`pixi run test-all` includes slow tests that read the real lake.

## The lake's data

Lives in `fxt-lake/data/` (gitignored), found through the `FXTLAKE_DATA` env var,
which every project sets in its `pixi.toml` `[activation.env]`. Never hard-code
the path.
