#2026 11 28 component contract spec

---
title: Component Contract Spec — Registered Components for fxtlab.research
purpose: Defines what a pipeline component is (sampler, labeler, side rule, feature group, weighting, model, sizer, CV, backtest, exit), how one is declared, identified, hashed, wired to its inputs and validated, the table contract each kind must produce, the package layout of the rebuilt fxtlab.research, and the transition from the current code (moved to fxtlab.research_v1). Step 1 of the rebuild; the experiment spec and runner (step 4) build on it.
version: 0.2
last_modified: 2026-11-28
status: proposal (not built)
supersedes: on approval, the hashing and registration parts of 2026-11-09-ml-pipeline-spec-v3.md (§3.2, §5.4, §4.4 registration) for new code; that spec stays the record of v1 as built and of every result so far
related: 2026-11-28-feature-library-spec.md (feature groups = one component kind here; its §10 "hashes must not change" is dropped), 2026-11-09-ml-pipeline-spec-v3.md (design rules §2, contracts §4–§9, registry §10)
---

# Component Contract Spec

## Revision Log

| Version | Date | Summary |
|---|---|---|
| 0.1 | 2026-11-28 | First proposal: component kinds, declaration, config hash vs artifact key, inputs, per-kind table contracts, target kinds and compatibility checks, package layout, v1 → v2 transition and parity. Old hashes are discarded (approved 2026-11-28). |
| 0.2 | 2026-11-28 | §4 expanded: worked example of config hashes and artifact keys through a chain, what the key is used for (storage, reuse, lineage, run records), and that an artifact key identifies an output, not an experiment. Open question 1 decided: the bars `data_id` is the bar format only; date coverage is tracked separately (new §4.3), and extending data rebuilds an artifact in place under the same key. |

---

## 1. Goals

1. **Adding a component is one file**, possibly one folder: a config class (its parameters) and a function (its work). A new sampler, a tweaked triple barrier, a new labeler or a new feature group needs nothing else changed: building, storage, lineage, the registry, the harness and (later) the GUI pick it up.
2. **Every component self-describes**: kind, name, version, parameters with types, bounds and descriptions, what it reads and what it produces. That's what a catalog and a GUI read.
3. **Results are reproducible and comparable.** Identity comes from parameters plus inputs, never from file locations or run order. Design rules §2 of the pipeline spec all still hold.
4. **Mismatches fail before anything runs.** A model that can't use a labeler's target, a sizer that needs probabilities a model doesn't produce, or a feature group whose inputs aren't built is an error when the experiment is planned.

---

## 2. Component kinds

| kind | produces | stored in `data/research/`? | v1 equivalent |
|---|---|---|---|
| `sampler` | events | yes | `SamplerConfig` + `@register_sampler` |
| `labeler` | labels | yes | touch pass + side labels (two stages) |
| `side_rule` | a side per event (a mapping, used by labelers) | no | `SIDE_RULES` |
| `feature_group` | features (by join kind) | yes | `FeatureSetConfig` + `FEATURE_BUILDERS` |
| `weighting` | sample weights | yes | `SampleWeightsConfig` |
| `model` | out-of-fold predictions | per run (`predictions/run=…`) | `ModelConfig` subclasses |
| `sizer` | position sizes | no (in predictions) | `SizerConfig` rules |
| `cv` | folds | no | `WalkForwardConfig` |
| `backtest` | trades and costs | no (in predictions) | `BacktestConfig` |
| `exit` | exit policy for the backtest | no | not built (§11.1) |

**Stage components** (`sampler`, `labeler`, `feature_group`, `weighting`) write tables. **Harness components** (the rest) run inside an evaluation and are recorded with the run. Both use the same declaration, registry and hash rules; they differ only in whether a builder stores their output.

---

## 3. Declaring a component

```python
# fxtlab/research/components/samplers/cusum.py
from fxtlab.research.core import component, ComponentConfig, Bars
from fxtlab.research.components.samplers.base import SamplerConfig, EVENTS

@component(kind="sampler", name="cusum", version=1)
class CusumSampler(SamplerConfig):
    """Two-sided CUSUM on vol-normalized hourly log returns."""
    interval: Interval = "1HOUR"
    h: float = Field(3.0, gt=0, description="threshold in vol units")
    vol_span: int = Field(120, ge=2, description="EWMA span, bars")
    warmup: int = Field(48, ge=0)
    max_gap_hours: float = Field(3.0, gt=0)

    def requires(self) -> tuple[InputDecl, ...]:
        return (Bars(self.interval, columns=("time", "mid_close")),)

    def label(self) -> str:                      # used in strategy_id
        return f"cusum_h{self.h:g}"

@CusumSampler.implementation
def detect(inputs: Inputs, cfg: CusumSampler) -> pl.DataFrame:
    bars = inputs.bars(cfg.interval)
    ...  # returns EVENTS core columns + any extras
```

- **`@component(kind, name, version)`** registers the class. `(kind, name, version)` must be unique; the type id is `"sampler/cusum@1"`.
- **The config holds parameters only**, as pydantic fields. `Field(description=…, ge=…, le=…)` feeds validation, the catalog and GUI forms (`model_json_schema()`). The class docstring is the component's description.
- **`requires()`** declares inputs (§5). It's a method, so inputs can depend on parameters (a 4-hour sampler reads 4-hour bars).
- **`.implementation`** attaches exactly one pure function: `(inputs, cfg) → DataFrame`. No file I/O, no global state, no clock. The builder does loading, validation and writing.
- **Version bumps** are for changes in meaning: a new default, different math, a bug fix that changes outputs. Every registered version stays importable so stored files can still be read and described. A changed implementation with the same version is caught by `code_version` in the metadata and by the golden tests.
- **Folder per kind, file (or folder) per component** (§9). A component that needs several modules (triple barrier) gets its own folder.

### 3.1 Base class per kind

Each kind has a base config in `components/<kind>/base.py` that fixes what all members share and provides the kind's table contract:

| base | shared fields / methods |
|---|---|
| `SamplerConfig` | `interval`, `label()` |
| `LabelerConfig` | `side_rule` (name of a `side_rule` component), `target_kind()` (§6) |
| `FeatureGroupConfig` | `join` (class-level), `specs()`, `names()`, `signed_names()` (feature library spec §5) |
| `WeightingConfig` | `clock_interval` |
| `ModelConfig` | `accepts` (target kinds), `outputs` (§6), `sample_weight` |
| `SizerConfig` | `needs` (model outputs it reads), `cap` |

---

## 4. Identity: config hash and artifact key

v1 put upstream hashes inside configs (`events_hash`, `touches_hash`, `labels_hash`). That ties a config to one upstream and makes an experiment file need hashes the user can't know in advance. v2 separates the two:

```
config_hash  = sha256(canonical({"type": "sampler/cusum@1", "payload": params}))[:12]
artifact_key = sha256(canonical({"config": config_hash,
                                 "inputs": {role: artifact_key or data_id, …}}))[:12]
```

| | config hash | artifact key |
|---|---|---|
| answers | what are the settings? | what was this output made from? |
| depends on | the component's type id + its own parameters | its config hash + the keys (or data ids) of every input |
| exists for | every component, stage and harness | stage components only (they store tables) |
| changes when | a parameter of *this* component changes | anything upstream changes, or this config does |

- **`config_hash`** is a separate, stable representation of a component's settings: "CUSUM with h = 3" has the same hash whatever feeds it or follows it.
- **`artifact_key`** identifies **one stored output**, not an experiment. Experiments that use the same chain share its artifacts; a run is identified by its own `run_id`.
- **Roles** come from `requires()` (`events`, `labels`, …). A labeler doesn't name its sampler; the experiment wires it (step 4), and the planner computes keys bottom-up.
- **Data inputs** (lake bars, ticks, external files) contribute a `data_id`: the bar **format** only, i.e. interval plus the stamp type id (`BarsMeta` type id). Never date coverage or file hashes (§4.3).
- **Hash rules carried over from v1** (pipeline spec §3.2): no `int | float` unions, no sets, NaN/inf rejected, `Field(exclude=True)` for non-semantic fields, collision check on write, golden tests pinning hashes. Checked when the class is defined.
- **Harness components** have a `config_hash` only. A run records every component by role (registry `run_configs`), plus the artifact keys of every stage table it read.

All v1 hashes are discarded (approved 2026-11-28). v1 outputs stay in `data/research_v1/` until the parity check passes (§10).

### 4.1 Worked example

```
stage    component                      config  inputs                 artifact key
events   sampler/cusum@1, h=3           A       bars: 1HOUR format     K1 = H(A, {bars: 1HOUR@v})
labels   labeler/triple_barrier@1,      B       events: K1             K2 = H(B, {events: K1,
         k=1, n=48, side_rule=follow            bars: 1HOUR, 1MIN                 bars_1h: …, bars_1m: …})
weights  weighting/uniqueness@1         C       labels: K2             K3 = H(C, {labels: K2})
```

**Change one upstream parameter** (`h` = 4):

```
events   A′  → K1′
labels   B   → K2′     (config unchanged, input changed)
weights  C   → K3′     (config unchanged, input changed)
```

B and C keep their config hashes, so "every result that used labeler B" is still one query across samplers. Only the keys, and therefore the stored outputs, are new. In v1 the labels config held `touches_hash`, so the same change gave the labeler a new hash too.

**Two experiments that differ only in the model** (logistic vs GBM) plan the same K1, K2, K3 and the same feature keys. Both read the same stored tables; nothing is rebuilt. The runs differ only in their model's config hash and their `run_id`.

**Follow vs fade** are two labeler configs (B, B′) on the same events K1, so two label keys (K2, K2′). Both reuse the triple barrier's touch cache, which is keyed without the side rule (§6.3).

### 4.2 What the artifact key is used for

1. **Storage location.** `data/research/labels/key=K2/source=…/market=…/symbol=…/year=…/SYMBOL-YYYY.parquet`. Symbols and years are partitions *under* the key, so one key folder holds every symbol built with that chain.
2. **Reuse.** The planner computes every key before building anything, from the experiment's configs alone. An artifact that already exists for the symbols needed is not rebuilt.
3. **Lineage.** The registry stores each artifact as (key, config hash, `{role: input key}`), a graph that can be walked from any prediction back to the bars.
4. **Run records.** A run records the artifact keys of the stage tables it read and the config hashes of its harness components (model, sizer, CV, backtest), which have no stored table.
5. **Collision check.** Writing under `key=K/` with metadata whose config or input keys differ raises, as v1's `ConfigCollisionError` does for config hashes.

### 4.3 Data coverage (decided 2026-11-28)

The time span a dataset covers is **not part of any key**. Adding a year of bars keeps every key and extends the artifacts in place. Coverage is tracked where it belongs:

| where | what it records |
|---|---|
| file layout | one file per `(symbol, year)` for year-partitioned stages |
| `ArtifactMeta` | `year`, `rows`, first/last key time in the file, `inputs` (every upstream file read, with sha256) |
| registry `artifacts` | per file: key, symbol, year, rows, created time, `present` |
| inventory / catalog | symbols and years present per key (`research-configs` today) |
| run record | `data_start`, `data_end`, and the sha256 of every artifact file read |

**Extending data rebuilds, it doesn't append.** Stages walk all years in one pass, and a new year can change values near the old edge:
- labels near the old end of data: `insufficient_data / end_of_data` events become resolvable;
- weights: late-December labels overlap January labels, so their uniqueness changes;
- prepending earlier data shifts the first week of events (pipeline spec §5.1).

So when an artifact's inputs change, the builder rebuilds that artifact for the affected symbol across all years, under the same key. The **staleness check** compares each file's recorded input sha256s against the current upstream files, so an artifact built before new bars arrived is flagged until it's rebuilt. A run's own record of file sha256s keeps it exactly identifiable even after the artifact is rebuilt.

---

## 5. Inputs

```python
class Bars(InputDecl):        interval: Interval; columns: tuple[str, ...]; symbols: Symbols = "self"
class Ticks(InputDecl):       only_when: str | None = None        # e.g. ties in the triple barrier
class Upstream(InputDecl):    role: str; kind: Kind               # events, labels, …
class External(InputDecl):    source: str                         # release / interval feature data
```

- `symbols = "self"` is the target symbol; a tuple or a basket name (e.g. the `cross` group's basket) loads others. The planner checks they're built.
- `Inputs` hands the implementation loaded, typed frames: `inputs.bars("1HOUR")`, `inputs.upstream("events")`, `inputs.bars("1HOUR", symbol="USDJPY")`. Only declared inputs are available, so lineage (`inputs` in the metadata) is complete by construction.
- **Lazy inputs** (ticks for rare ties) are declared too; the loader records only files actually opened, as v1 does.

---

## 6. Table contracts

A contract is a frozen description: key columns, core columns with dtypes, sort order, and invariant checks. The builder validates every implementation output against its kind's contract before writing (as `check_detected` does today), adds builder-owned columns, and records the checks in the metadata. Extras are allowed after the core columns; downstream components read only core columns unless they declare an extra by name.

### 6.1 Per kind

| kind | core columns | builder adds | key invariants |
|---|---|---|---|
| `sampler` → events | `t0`, `direction` (i8 ±1), `price_t0` | `event_id`, `symbol` | `t0` unique, sorted; point-in-time |
| `labeler` → labels | `event_id`, `t0`, `side` (i8), `t1`, `ret` (side-adjusted log return), `target`, `status` (`ok` / `insufficient_data`), `reason` | `symbol`, `strategy_id` | one row per event; `t1 > t0` when `ok`; target null exactly when insufficient |
| `feature_group` → features | by join kind (feature library spec §7) | `symbol` | as that spec |
| `weighting` → weights | `event_id`, `life_start`, `life_end`, `uniqueness`, `weight` (+ named alternatives) | `symbol` | weights finite ≥ 0; mean 1 over `ok` rows |
| `model` → predictions | `event_id`, `fold`, plus its declared `outputs` | run columns | out-of-fold only |
| `sizer` | `size` ≥ 0 | | `size ≤ cap` |

**`t1` is the one requirement that makes labelers swappable.** Purging, the embargo and uniqueness weights depend on each label's life `[t0, t1)`. A labeler with no natural exit (e.g. "return over the next 24 bars") still sets `t1` to the end of its horizon.

### 6.2 Target kinds and compatibility

A labeler declares what its `target` is; models declare what they accept and what they output; sizers declare what they need. The planner checks these before running anything.

| labeler `target_kind()` | `target` dtype | metadata | examples |
|---|---|---|---|
| `binary` | i8 0/1 | — | meta-label (pt = 1) |
| `multiclass` | i8 class index | `classes` (ordered names) | `sl` / `timeout` / `pt` |
| `regression` | f64 | — | side-adjusted return |

The triple-barrier labeler can offer all three from one scan (`target = "meta" | "outcome" | "return"` parameter); each choice is a different config.

| model `outputs` | meaning | sizers that can use it |
|---|---|---|
| `prob` | P(target = 1) | `threshold`, `linear`, `above_prior` |
| `class_probs` | one probability per class | `expected_value` (needs classes `pt`, `sl`) |
| `score` | a ranking score | `threshold` on score, `top_fraction` |
| `expected_ret` | predicted return | `expected_value` |

`take_all` accepts any target and outputs nothing a sizer needs.

### 6.3 Private intermediates

A component may cache an expensive intermediate it owns. The triple barrier's side-agnostic touch pass is the example: follow and fade share one scan. A cache is declared by the component (`cache = ("touches", TouchParams)`), keyed by the hash of the parameters that affect it plus the same inputs, stored under `data/research/<kind>/_cache/<name>/key=…/`, and listed in the output's `inputs`. It isn't a pipeline stage, an experiment never references it, and deleting it only costs a rebuild. In v1 the touch pass was a stage of its own; in v2 it's the triple-barrier labeler's cache.

---

## 7. Side rules

A `side_rule` is a tiny harness-style component: `(direction) → side`, registered by name (`follow`, `fade`). Labelers reference one by name in `side_rule`, which is part of the labeler's config hash, so follow and fade remain two labels outputs. `strategy_id` = sampler `label()` + `_` + side rule name, built by the builder. Later rules (e.g. "follow only in session X") are just more components; anything that needs data beyond `direction` is a feature for the meta-model instead (pipeline spec §5.4, "where rules belong").

---

## 8. Registry, catalog and discovery

```python
from fxtlab.research.core import components

components.get("sampler", "cusum")             # latest version's config class
components.get("sampler", "cusum", version=1)
components.list("labeler")                      # every registered labeler
components.catalog()                            # kind, name, version, docstring, param JSON schema,
                                                # requires(), contract, target kinds / outputs
```

- **Discovery is explicit**: each `components/<kind>/__init__.py` imports its modules, so importing `fxtlab.research.components` registers everything, in a fixed order. No import-time scanning of folders.
- **External components later**: an entry-point group (`fxtlab.components`) can register components from another package without touching `fxt`. Not needed yet.
- `pixi run components [--kind sampler] [--json]` prints the catalog; `research-configs` (v1 §3.5) becomes the inventory of **built artifacts** by artifact key, with each artifact's config hash, input keys, and symbols and years present.

---

## 9. Package layout (v2)

```
fxtlab/research/
    core/
        component.py      @component, ComponentConfig, registry, catalog
        hashing.py        canonical JSON, config_hash, artifact_key, hash rules
        inputs.py         InputDecl (Bars, Ticks, Upstream, External), Inputs loader
        contracts.py      TableContract, checks, CheckRecord
        meta.py           ArtifactMeta (stage, type id, config, config_hash, artifact_key, input keys,
                          coverage, inputs, checks, code_version)
        store.py          write/read artifacts, collision check, atomic writes
        paths.py          Research path builder (key= folders, _cache)
        builder.py        build(component, inputs) → validate → write; one code path for every stage kind
    components/
        samplers/         base.py, cusum.py, random_entry.py
        labelers/         base.py, triple_barrier/ (config.py, touch.py, side.py, cache.py)
        side_rules/       base.py, basic.py (follow, fade)
        features/         base.py (feature library spec), baseline.py, trend.py, flow.py, cross.py
        weightings/       base.py, uniqueness.py
        models/           base.py, take_all.py, logistic.py, gbm.py, gbm_multiclass.py
        sizers/           base.py, rules.py
        cv/               walk_forward.py
        backtest/         simple.py
    pipeline/             experiment spec, planner, runner (step 4)
    harness/              folds, metrics, stats, evaluate, baselines (ported)
    registry/             experiments DB (ported; study id added, step 4)
```

Adding a sampler = a new file in `components/samplers/` plus one import line in its `__init__.py`. Adding a triple-barrier variant = a new version or a new component in `labelers/triple_barrier/` (or a sibling folder for a different labeling method).

---

## 10. Transition from v1

1. **Move, don't fork.** `git mv src/fxtlab/research src/fxtlab/research_v1`; fix imports (`fxtlab.research_v1…`) and point `fxtlab.apps.research.*` and `research-chain` at it. v1 keeps working unchanged; its tests still pass.
2. **Move the data with it.** `data/research/` → `data/research_v1/`; `data/experiments.db` → `data/experiments_v1.db` (settings paths updated for v1). v2 starts with empty roots.
3. **Build v2 at `fxtlab.research`** in the order of §11. Each ported component gets a **parity test against v1 on real EURJPY 2020**: same values (events, labels, weights, features, predictions), not the same hashes.
4. **Trial history carries over.** When the v2 registry exists, v1 runs are imported once as study `v1`, so every trial already made still counts toward the deflated Sharpe (pipeline spec §9.6) and the lockbox guard still knows 2024 is untouched. Re-running an analysis in a new study does not reset the trial count.
5. **Switch the CLIs** to v2 one stage at a time, as each passes parity.
6. **Delete `fxtlab.research_v1`** and `data/research_v1/` once every stage has passed parity and the CLIs use v2. Keep `experiments_v1.db` (it's small, and it's the record behind the imported study).

---

## 11. Build order (step 1 of the rebuild = this spec)

1. **Core:** `@component`, registry, hashing (`config_hash`, `artifact_key`), `TableContract`, `ArtifactMeta`, store, paths, builder, staleness check. Tests: hash rules, golden hashes and keys for a toy two-stage chain (including "changing an upstream parameter changes downstream keys but not downstream config hashes"), collision, contract checks, "only declared inputs are visible", "extending input data keeps the key and rebuilds".
2. **Samplers:** `cusum`, `random_entry` on the new core. Parity with v1 events.
3. **Features:** `FeatureGroupConfig` (feature library spec) and the four `bar` groups. Parity with v1 features.
4. **Labelers + side rules:** triple barrier with its touch cache; `follow`, `fade`; `target` options. Parity with v1 touches and labels.
5. **Weightings:** uniqueness. Parity with v1 weights.
6. **Harness components:** models, sizers with the §6.2 compatibility checks; CV; backtest. Parity with a recorded v1 run's predictions.
7. Then the experiment spec, planner and runner (rebuild step 4), registry with study ids and the v1 import.

---

## 12. Open questions

1. ~~**Bars `data_id`**~~ — **decided 2026-11-28:** the bar format only (interval + stamp type id). Coverage is tracked by files, metadata, the registry and run records (§4.3); extending data rebuilds artifacts in place under the same key.
2. **Per-symbol vs pooled artifacts:** stage tables stay per symbol (as v1). A component that inherently needs all symbols at once (a cross-sectional rank) still writes per symbol, with the other symbols as declared inputs. Confirm when the first such group exists.
3. **Where predictions live:** keep `predictions/run=<run_id>/` (keyed by run), or key them by the model's artifact key over its inputs so identical runs share files? Leaning: by run, as now; the trades hash already identifies identical runs.