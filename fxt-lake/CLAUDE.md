# fxt-lake (`fxtlake`)

The data lake. Self-contained: no imports from `fxtlab`.

## Layout

- `src/fxtlake/core/`       low-level pieces: versioned models, io (ParquetStore, partitioned dirs), checks, hashing
- `src/fxtlake/term/`       terminal helpers (prompts, click)
- `src/fxtlake/paths.py`    `Lake`, `LakeKey`, `LakeType`
- `src/fxtlake/models/`     file metadata models (RawMeta, BarsMeta, ...)
- `src/fxtlake/ingest/`     downloads -> yearly raw files
- `src/fxtlake/derived/`    raw -> derived (bars)
- `src/fxtlake/custom/`     custom series (e.g. currency strength)
- `src/fxtlake/apps/`       CLI apps, only with the `apps` extra
- `src/fxtlake/settings.py`, `services.py`  lake location + singletons (`get_lake()`)

## Rules

- Library code (everything outside `apps/`) must not import app-only deps
  (textual, rapidfuzz, dukascopy-python). `pixi run -e lib test` checks this.
- Runtime deps go in `pyproject.toml`, not `pixi.toml`.
- `PARQUET_NAMESPACE = "fxt-data"` is part of the file format: never change it.
- The lake location comes from `FXTLAKE_DATA`; never hard-code `data/`.

## Commands

```bash
pixi run test            # fast tests
pixi run -e lib test     # same, without the apps extra
pixi run test-all        # + slow tests against the real lake
pixi run ingest | derive | custom | lake-check
```
