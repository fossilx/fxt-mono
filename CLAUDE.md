# fxt monorepo

Independent projects in one repo. Each Python project is its own pixi project
with its own environment; run commands from inside the project's folder.

| folder        | what                                   | package    |
|---------------|----------------------------------------|------------|
| `fxt-lake/`   | data lake: ingest, derive, read        | `fxtlake`  |
| `fxt-lab/`    | experiments for ML and manual trading  | `fxtlab`   |
| `fxt-journal/`| gui app for training/strat dev         |            |



## Dependency rules

- `fxt-lake` depends on nothing else in this repo. Never import `fxtlab` or
  `fxt_journal` from `fxtlake`.
- `fxt-lab` depends on `fxt-lake` (editable path dependency in `fxt-lab/pixi.toml`).
- `fxt-journal` is an independent project. It may depend on `fxt-lake` in the
  future. Don't change anything in `fxt-journal/` unless explicitly asked; if a
  change elsewhere (e.g. to the `fxtlake` API) could affect it, say so instead.

- New lake code goes in `fxtlake` only if it makes sense without `fxtlab`
  (raw data, bars, custom series, metadata). Anything with research choices
  (features, events, labels, weights) goes in `fxtlab`.

Each project has its own `CLAUDE.md` with its layout, apps and rules.



## Running things

Each project should have a similar structure and set of pixi tasks depending
on what it is. You should `cd` into the relevant project dir to run them, or...
if you'd rather start in the repo root, you can provide the pixi manifest in
the command. The following two both work:
```sh
cd fxt-lake && pixi run test
#or
pixi run --manifest-path fxt-lake/pixi.toml test
```


### for testing

From within each project dir, you should be able to run the
following for testing:
```sh
pixi run test   #possible alias: pixi run tests
```
This command should run the tests you will normally be using.

For complex libs with different test groups, additional test tasks may be added
with names in the format: `test-<GROUP>`. For example, `fxt-lake` and `fxt-lab` 
have two designations: normal tests and slow tests, and provides the commands:
```sh
pixi run test
pixi run test-slow
pixi run test-all
```

### for apps

This only applies to `fxt-journal` as of now, but if the project has a single 
entry point:
```sh
pixi run app
```


### for terminal utils
Each project can also provide custom command-line apps. They should be
documented to some degree in their relevant projects. 

For example, the `fxt-lake` project should include term utils for:
- ingesting data into the lake
  - downloading
  - consolidation/prep
- creating derived series
  - ie OHLC bars (1min, 1hr, etc)
  - creating custom derived series (ie for indicators)






## The lake's data

Lives in `fxt-lake/data/` (gitignored), found through the `FXTLAKE_DATA` env var,
which every project sets in its `pixi.toml` `[activation.env]`. Never hard-code
the path.
