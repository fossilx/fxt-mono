# fxt monorepo

Independent projects in one repo. Each Python project is its own pixi project
with its own environment; run commands from inside the project's folder.

| folder        | what                                   | package    |
|---------------|----------------------------------------|------------|
| `fxt-lake/`   | data lake: ingest, derive, read        | `fxtlake`  |
| `fxt-lab/`    | experiments for ML and manual trading  | `fxtlab`   |
| `fxt-journal/`| gui app for training/strat dev         |            |



## Dependency rules

- `fxt-lake` depends on nothing else in this repo. Never import `fxt` from `fxtlake`.
- `fxt-lab` depends on `fxt-lake` (editable path dependency in `fxt-lab/pixi.toml`).
- `fxt-journal` might depend on `fxt-lake` in the future

- New lake code goes in `fxtlake` only if it makes sense without `fxtlab`
  (raw data, bars, custom series, metadata). Anything with research choices
  (features, events, labels, weights) goes in `fxtlab`.





## Running things

Each project should have a similar structure and set of pixi tasks depending
on what it is. From within each project dir, you should be able to run...

For testing: 
  - `pixi run test` or `pixi run tests` (all but slow)
  - `pixi run test-slow` (just slow, may access datalake)
  - `pixi run test-all` (both normal, and slow)

If the project has a single entry point:
- `pixi run app`

Each project can also provide custom command-line apps. They should be
documented to some degree in their relevant projects. For example, the 
`fxt-data` project should include apps for:
- injesting data into the lake
- creating derived series -- ie OHLC bars (1min, 1hr, etc)


For testing
```bash
#tests
cd fxt-lake && pixi run test      # or: pixi run --manifest-path fxt-lake/pixi.toml test
cd fxt-lab && pixi run test
cd fxt-journal && pixi run test

#for apps:
cd fxt-journal && pixi run app
```



## The lake's data

Lives in `fxt-lake/data/` (gitignored), found through the `FXTLAKE_DATA` env var,
which every project sets in its `pixi.toml` `[activation.env]`. Never hard-code
the path.
