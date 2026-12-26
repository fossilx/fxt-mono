# `fxt` monorepo

The repo contains the following:
1. `libs`: libraries, probably written in python
2. `apps`: code-bases that aren't deps, such as for apps
3. `data`: symlink to the datalake directory (not visible in repo)

- Each project is its own pixi project, with its own environment.
- Each command should be executed from within each project's folder.


**libraries**

| folder             | what                                   | package        |
|--------------------|----------------------------------------|----------------|
| `libs/fxt-lake/`   | data lake: ingest, derive, read        | `fxtlake`      |
| `libs/fxt-lab/`    | experiments for ML and manual trading  | `fxtlab`       |
| `libs/fxt-shell/`  | app shell using qml for gui apps       | `fxtshell`     |

**apps**

These may change at any time, but it currently has (or will have)...

| folder             | what                                                    |
|--------------------|---------------------------------------------------------|
| `apps/fxt-charts/` | test app to verify charting works for future app        |
| `apps/fxt-journal/`| gui app for training/strat dev (WIP)                    |
| `apps/fxt-replay/` | financial replay app (WIP)                              |


## Content

- New lake code goes in `fxtlake` only if it makes sense without `fxtlab`
  (raw data, bars, custom series, metadata). Anything with research choices
  (features, events, labels, weights) goes in `fxtlab`.

- Each project has its own `CLAUDE.md` with its layout, apps and rules.





## Dependency rules
The top-level directories starting with `fxt-` are libs that are meant to be
used by other libs and/or the projects in the `apps` dir. Any cross-repo deps
are specified as editable dependencies within that project's `toml` file, 
usually `pixi.toml`, but may be `pyproject.toml`.

Nothing in the repo may depend on a project in `apps/`. If something there 
needs to be shared, move that part into a library at the root.

**libraries**
- `fxt-lake`: should **never** depend on anything else in the repo.
- `fxt-lab`: depends on `fxt-lake`
- `fxt-shell`: no `fxt-` deps as of yet

**apps**
- `fxt-journal`: currently an independent project
  - gui will probably eventually be updated to depend on `fxt-shell`
  - data loading may be updated to depend on `fxt-lake`
  - for now, unless explicitly asked, don't modify `fxt-journal`. if a change
    elsewhere would impact `fxt-journal`, say so instead.

- `fxt-charts`: depends on `fxt-shell`
- `fxt-replay`: will depend on `fxt-shell`, and probably `fxt-lake`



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

They will probably provide the following entry point:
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

- Lives in the monorepo root within `data/` (gitignored), This should be a symlink
  to the actual data location (with the `lake` and `ingest` dirs).
- within each project, it is found through the `FXTLAKE_DATA` env var,
  which every project sets in its `pixi.toml` `[activation.env]`. 
  Never hard-code the path.
