"""One build path for every stage component (component contract spec §4–§6).

```python
key = plan_key(cfg, source, upstream={"events": events_key})   # pure: no I/O, no data loaded
res = build(cfg, ds, research=research, source=source, upstream={"events": events_key})
```

``build``:

1. computes the artifact key (``plan_key``);
2. reuses an existing artifact unless it's stale (inputs changed) or ``rebuild="always"``;
3. hands the implementation lazy, declared-only ``Inputs``;
4. checks the output against the kind's contract, lets the kind add builder columns
   (``finalize``), validates the result;
5. splits by year of the contract's ``time_column`` and writes every file of the dataset
   together, replacing older files under the same key.

A ``DataSource`` supplies lake and external data: a ``data_id`` per declaration (the data's
*format*, never its coverage, §4.3), loaded frames with their file refs, and current file
hashes for the staleness check.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

import polars as pl

from .cache import CacheContext
from .component import BuildContext, ComponentConfig, ComponentError
from .hashing import artifact_key, is_hash
from .inputs import InputDecl, Inputs, Loaded, Upstream
from .meta import ArtifactMeta, SymbolKey, FileRef
from .paths import Research
from .store import (
    ArtifactCollisionError,
    read_artifact,
    read_metas,
    stale_inputs,
    write_artifact_set,
)

__all__ = ["BuildError", "BuildResult", "DataSource", "build", "input_keys", "plan_key"]


class BuildError(RuntimeError):
    pass


class DataSource(Protocol):
    def data_id(self, decl: InputDecl) -> str:
        """Identity of the data's format, e.g. ``"bars/1HOUR@BarsMeta@2"``. Not its coverage."""
        ...

    def load(self, decl: InputDecl, ds: SymbolKey) -> Loaded:
        """Load a data input for one dataset (``decl.symbol`` may name another symbol)."""
        ...

    def sha256(self, ref: FileRef) -> str | None:
        """Current sha256 of a lake/external file, or None if it no longer exists."""
        ...


@dataclass(frozen=True)
class BuildResult:
    kind: str
    typeid: str
    config_hash: str
    artifact_key: str
    dataset: SymbolKey
    paths: tuple[Path, ...]
    rows: int
    status: Literal["built", "rebuilt", "reused"]
    stale: tuple[FileRef, ...] = field(default=())
    cache: tuple[tuple[str, str], ...] = field(default=())   # (name, hit|miss) per cached() call


def _stage_config(cfg: ComponentConfig) -> None:
    if not cfg.kind.is_stage:
        raise ComponentError(f"{cfg.typeid()} is a {cfg.kind.value}: harness components aren't built")


def input_keys(cfg: ComponentConfig, source: DataSource, upstream: Mapping[str, str]) -> dict[str, str]:
    """``{role: upstream artifact key or data id}`` for every declared input."""
    decls = cfg.requires()
    roles = [d.role for d in decls]
    if len(set(roles)) != len(roles):
        raise ComponentError(f"{cfg.typeid()}: duplicate input roles {roles}")
    wanted = {d.role for d in decls if isinstance(d, Upstream)}
    extra = set(upstream) - wanted
    missing = wanted - set(upstream)
    if extra or missing:
        raise BuildError(f"{cfg.typeid()}: upstream roles missing {sorted(missing)}, "
                         f"unexpected {sorted(extra)}")
    keys: dict[str, str] = {}
    for d in decls:
        if isinstance(d, Upstream):
            if not is_hash(upstream[d.role]):
                raise BuildError(f"{cfg.typeid()}: {d.role}={upstream[d.role]!r} isn't an artifact key")
            keys[d.role] = upstream[d.role]
        else:
            keys[d.role] = source.data_id(d)
    return keys


def plan_key(cfg: ComponentConfig, source: DataSource, upstream: Mapping[str, str] | None = None) -> str:
    """The artifact key ``build`` would write under. Pure: loads nothing."""
    _stage_config(cfg)
    return artifact_key(cfg.config_hash(), input_keys(cfg, source, upstream or {}))


def build(
    cfg: ComponentConfig,
    ds: SymbolKey,
    *,
    research: Research,
    source: DataSource,
    upstream: Mapping[str, str] | None = None,
    rebuild: Literal["if_stale", "always", "never"] = "if_stale",
    code_version: str | None = None,
) -> BuildResult:
    _stage_config(cfg)
    contract = cfg.contract
    assert contract is not None  # enforced at registration
    upstream = dict(upstream or {})
    keys = input_keys(cfg, source, upstream)
    chash = cfg.config_hash()
    key = artifact_key(chash, keys)

    # --- reuse -----------------------------------------------------------------------------
    def current(ref: FileRef) -> str | None:
        if ref.root == "research":
            p = research.root / ref.path
            return research.sha256(p) if p.exists() else None
        return source.sha256(ref)

    existing = read_metas(research, cfg.kind, key, ds)
    status: Literal["built", "rebuilt", "reused"] = "built"
    stale: list[FileRef] = []
    for m in existing:
        if (m.typeid, m.config, m.input_keys, m.artifact_key, m.dataset) != (
                cfg.typeid(), cfg.payload(), keys, key, ds):
            raise ArtifactCollisionError(
                f"key={key} for {ds.symbol} holds a file for {m.typeid} key={m.artifact_key} "
                "with a different identity")
    if existing:
        seen: set[tuple[str, str]] = set()
        for m in existing:
            for ref in stale_inputs(m, current):
                if (ref.root, ref.path) not in seen:
                    seen.add((ref.root, ref.path))
                    stale.append(ref)
        if rebuild == "never" or (rebuild == "if_stale" and not stale):
            paths = tuple(research.files(cfg.kind, key, ds))
            return BuildResult(cfg.kind.value, cfg.typeid(), chash, key, ds, paths,
                               sum(m.rows for m in existing), "reused", tuple(stale))
        status = "rebuilt"

    # --- run -------------------------------------------------------------------------------
    loaders = {}
    upstream_info: dict[str, dict] = {}
    upstream_years: dict[str, tuple[int, ...]] = {}
    for d in cfg.requires():
        if isinstance(d, Upstream):
            metas = read_metas(research, d.kind, upstream[d.role], ds)
            if not metas:
                raise BuildError(f"upstream {d.role} ({d.kind.value} key={upstream[d.role]}) isn't "
                                 f"built for {ds}")
            upstream_info[d.role] = {"typeid": metas[0].typeid, "config": metas[0].config,
                                     "artifact_key": metas[0].artifact_key}
            upstream_years[d.role] = tuple(sorted({m.year for m in metas if m.year is not None}))
            loaders[d.role] = _upstream_loader(research, d, upstream[d.role], ds)
        else:
            loaders[d.role] = _data_loader(source, d, ds)
    inputs = Inputs(loaders, cache=CacheContext(research, cfg.kind, ds, keys, current),
                    upstream_years=upstream_years)

    out = cfg.run(inputs)
    contract.check_output(out)
    ctx = BuildContext(source=ds.source, market=ds.market, symbol=ds.symbol,
                       config_hash=chash, artifact_key=key, upstream=upstream_info)
    out = cfg.finalize(out, ctx)
    out, checks = contract.validate(out)

    # --- split and write -------------------------------------------------------------------
    files = inputs.files_read()
    base = {"kind": cfg.kind, "typeid": cfg.typeid(), "config": cfg.payload(), "config_hash": chash,
                "artifact_key": key, "input_keys": keys, "dataset": ds, "inputs": files, "checks": checks,
                "code_version": code_version}

    parts: list[tuple[pl.DataFrame, ArtifactMeta]] = []
    if contract.partition_by_year:
        tcol = contract.time_column
        assert tcol is not None
        out_years = set(out[tcol].dt.year().unique().to_list()) if out.height else set()
        hinted = _partition_years(cfg, inputs)
        years = sorted(out_years | hinted)
        if not years:
            raise BuildError(f"{cfg.typeid()} for {ds.symbol}: no rows and no partition years")
        for y in years:
            part = out.filter(pl.col(tcol).dt.year() == y)
            parts.append((part, ArtifactMeta(**base, year=y, rows=part.height, **_coverage(part, tcol))))
    else:
        parts.append((out, ArtifactMeta(**base, year=None, rows=out.height,
                                        **_coverage(out, contract.time_column))))

    paths = write_artifact_set(research, parts)
    return BuildResult(cfg.kind.value, cfg.typeid(), chash, key, ds, tuple(paths), out.height,
                       status, tuple(stale), tuple(inputs.cache_events))


def _upstream_loader(research: Research, decl: Upstream, key: str, ds: SymbolKey):
    def load() -> Loaded:
        try:
            frame, refs = read_artifact(research, decl.kind, key, ds)
        except FileNotFoundError as exc:
            raise BuildError(f"upstream {decl.role} ({decl.kind.value} key={key}) isn't built for "
                             f"{ds.symbol}") from exc
        return Loaded(frame, refs)
    return load


def _data_loader(source: DataSource, decl: InputDecl, ds: SymbolKey):
    def load() -> Loaded:
        return source.load(decl, ds)
    return load


def _partition_years(cfg: ComponentConfig, inputs: Inputs) -> set[int]:
    """Optional hook: years that get a file even with no rows (e.g. every year with bars)."""
    fn = getattr(cfg, "partition_years", None)
    if fn is None:
        return set()
    years: Iterable[int] | None = fn(inputs)
    return set(years or ())


def _coverage(df: pl.DataFrame, tcol: str | None) -> dict:
    if tcol is None or df.height == 0:
        return {"first_time": None, "last_time": None}
    return {"first_time": df[tcol].min(), "last_time": df[tcol].max()}
