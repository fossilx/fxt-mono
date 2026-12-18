# fxt

ML research and trade management, built on the lake (`fxtlake`, in `../fxt-lake`).

## Layout

- `src/fxt/research/`   research framework: scopes, pipeline, harness, registry
- `src/fxt/manager/`    trade manager: broker, policies, features, metrics
- `src/fxt/apps/`       CLI apps and research projects (`fxt.apps.research.<group>.<project>`)
- `src/fxt/settings.py`, `paths.py`  fxt settings (`fxt.toml`, `fxt.env`), project paths
- `runs/`               research outputs, see `fxt.research.scopes`
- `jupyter/`            notebooks (jupytext percent-format `.py`)

## Rules

- Lake access goes through `fxtlake` (`from fxtlake.services import get_lake`).
  If something belongs in the lake, change it in `../fxt-lake`, not here.
- `fxt-lake` is an editable path dependency: edits there show up here immediately.

## Commands

```bash
pixi run test            # fast tests
pixi run -e lib test     # without app-only deps
pixi run test-all        # + slow tests against the real lake
pixi run research | reader | example
pixi run -e notebook lab
```
