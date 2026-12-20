#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.core.store`

Reading and writing artifacts (component contract spec §4.2, §4.3).

Each file carries its `ArtifactMeta` in the parquet footer through ParquetStore
(the same `type` + `json` envelope as lake files), so a file always says what
it is, without any side table.

- `write_artifact_set` writes every file of one `(artifact key, dataset)`
  together and removes that dataset's files the new set doesn't contain:
  extending data **rebuilds** an artifact in place under the same key (§4.3).
  ParquetStore writes each file atomically (tmp + rename).
- Collision check: files already under `key=…/` whose meta has a different
  identity raise `ArtifactCollisionError`.
- `stale_inputs` compares the input sha256s a file recorded with today's.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import polars as pl

from fxtlake.core.versioned import JSON_KEY, TYPE_KEY, MissingEnvelopeError, to_kv

from .kinds import Kind
from .meta import RESEARCH_MODELS, ArtifactMeta, FileRef, SymbolKey
from .paths import Research

__all__ = [
    "ArtifactCollisionError",
    "read_artifact",
    "read_meta",
    "read_metas",
    "stale_inputs",
    "write_artifact_set",
]


class ArtifactCollisionError(RuntimeError):
    """ `key=…/` already holds an artifact with a different identity. """


#!================================================================================(80)
#! reading
#!--------------------------------------------------------------------------------(80)
def read_meta(research: Research, path: Path) -> ArtifactMeta:
    kv = research.parquet_store().read_meta(path)
    if TYPE_KEY not in kv or JSON_KEY not in kv:
        raise MissingEnvelopeError(f"{path}: no research metadata")
    model = RESEARCH_MODELS.get_model(kv[TYPE_KEY])
    if not issubclass(model, ArtifactMeta):
        raise TypeError(f"{path}: holds {kv[TYPE_KEY]}, not an artifact meta")
    return model.from_json(kv[JSON_KEY])


def read_metas(research: Research, kind: Kind, key: str, ds: SymbolKey | None = None) -> list[ArtifactMeta]:
    return [read_meta(research, p) for p in research.files(kind, key, ds)]


def read_artifact(
    research: Research, kind: Kind, key: str, ds: SymbolKey
) -> tuple[pl.DataFrame, tuple[FileRef, ...]]:
    """ All files of one dataset under a key, concatenated, plus a FileRef per file. """
    paths = research.files(kind, key, ds)
    if not paths:
        raise FileNotFoundError(f"no {kind.value} artifact key={key} for {ds}")
    store = research.parquet_store()
    frames, refs = [], []
    for p in paths:
        meta = read_meta(research, p)
        if meta.artifact_key != key or meta.dataset != ds:
            raise ValueError(f"{p}: meta says key={meta.artifact_key} {meta.dataset}, path disagrees")
        frames.append(store.read_df(p))
        refs.append(FileRef(root="research", path=research.relative(p), sha256=research.sha256(p),
                            typeid=meta.typeid))
    return pl.concat(frames, how="vertical"), tuple(refs)


#!================================================================================(80)
#! writing
#!--------------------------------------------------------------------------------(80)
def _check_collision(research: Research, meta: ArtifactMeta) -> None:
    for p in research.files(meta.kind, meta.artifact_key):
        other = read_meta(research, p)
        if not other.same_identity(meta):
            raise ArtifactCollisionError(
                f"key={meta.artifact_key} already holds {other.typeid} key={other.artifact_key} "
                f"with a different config or inputs ({p})")


def _check_folder_columns(df: pl.DataFrame, meta: ArtifactMeta) -> None:
    """ A column named like a folder key must hold only that folder's value. """
    folder: dict[str, object] = {"source": meta.dataset.source, "market": meta.dataset.market,
                                 "symbol": meta.dataset.symbol}
    if meta.year is not None:
        folder["year"] = meta.year
    for col, value in folder.items():
        if col in df.columns and df.height:
            values = df[col].unique().to_list()
            if values != [value]:
                raise ValueError(f"column {col!r} holds {values}, folder says {value!r}")


def write_artifact_set(research: Research, parts: Sequence[tuple[pl.DataFrame, ArtifactMeta]]) -> list[Path]:
    """ Write all files of one (kind, artifact key, dataset); drop that dataset's old extras. """
    if not parts:
        raise ValueError("nothing to write")
    first = parts[0][1]
    for df, meta in parts:
        if (meta.kind, meta.artifact_key, meta.dataset) != (first.kind, first.artifact_key, first.dataset):
            raise ValueError("an artifact set must share kind, artifact key and dataset")
        if meta.rows != df.height:
            raise ValueError(f"meta.rows={meta.rows} but the frame has {df.height} rows")
        _check_folder_columns(df, meta)
    years = [m.year for _, m in parts]
    if len(set(years)) != len(years):
        raise ValueError(f"duplicate years in one artifact set: {years}")

    _check_collision(research, first)

    store = research.parquet_store()
    written = []
    for df, meta in parts:
        path = research.file_path(meta.kind, meta.artifact_key, meta.dataset, meta.year)
        store.write(df, path, metadata=to_kv(meta), overwrite=True)
        written.append(path)

    keep = set(written)
    for old in research.files(first.kind, first.artifact_key, first.dataset):
        if old not in keep:
            old.unlink()
            parent = old.parent
            if parent.name.startswith("year=") and not any(parent.iterdir()):
                parent.rmdir()
    return written


#!================================================================================(80)
#! staleness
#!--------------------------------------------------------------------------------(80)
def stale_inputs(
    meta: ArtifactMeta,
    current: Callable[[FileRef], str | None] | Mapping[tuple[str, str], str],
) -> list[FileRef]:
    """ Inputs whose current sha256 differs from the one recorded (or that are gone).

        `current` maps (root, path) to today's sha256, or is a function doing the
        lookup (returning None for a missing file).
    """
    if isinstance(current, Mapping):
        table = current
        def lookup(ref: FileRef) -> str | None:
            return table.get((ref.root, ref.path))
    else:
        lookup = current
    return [ref for ref in meta.inputs if lookup(ref) != ref.sha256]



