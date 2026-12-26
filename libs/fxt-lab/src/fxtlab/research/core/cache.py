#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.core.cache`

Private intermediates a component owns (component contract spec §6.3).

    touches = inputs.cached("touches", cfg.touch_params(), lambda: scan(...))

The first build computes and stores the frame; later builds whose cache key
matches, and whose recorded input files are unchanged, read it back instead.
The triple barrier uses this so follow and fade share one touch scan.

- cache key = content_hash("CacheKey@1", {kind, name, params, inputs}): `params`
  are only the settings that affect the intermediate (not e.g. the side rule),
  `inputs` the artifact's own input keys / data ids.
- stored at `<root>/<kind>/_cache/<name>/key=<cache key>/source=…/market=…/symbol=…/SYMBOL.parquet`
  with plain footer metadata (name, key, params, input file refs). Not an
  artifact: nothing else references it, deleting it only costs a rebuild.
- a hit adds the cache's recorded input files to the artifact's `inputs`, so
  lineage is the same whether or not the cache was used.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fxtlake.core.hashing import canonical_json, content_hash

from .kinds import Kind
from .meta import FileRef, SymbolKey
from .paths import Research

__all__ = ["CACHE_KEY_TYPE", "CacheContext", "cache_key"]

CACHE_KEY_TYPE = "CacheKey@1"


def cache_key(kind: Kind, name: str, params: Mapping[str, Any], inputs: Mapping[str, str]) -> str:
    return content_hash(CACHE_KEY_TYPE, {"kind": kind.value, "name": name, "params": dict(params),
                                         "inputs": dict(inputs)})


@dataclass(frozen=True)
class CacheContext:
    """ What `Inputs.cached` needs; the builder creates one per build. """
    research: Research
    kind: Kind
    dataset: SymbolKey
    input_keys: Mapping[str, str]
    current_sha256: Callable[[FileRef], str | None]

    def path(self, name: str, key: str) -> Path:
        return self.research.cache_dir(self.kind, name, key, self.dataset) / f"{self.dataset.symbol}.parquet"

    def lookup(self, name: str, key: str):
        """ (frame, refs) on a valid hit, else None. """
        path = self.path(name, key)
        if not path.exists():
            return None
        store = self.research.parquet_store()
        kv = store.read_meta(path)
        if kv.get("cache_key") != key:
            return None
        refs = tuple(FileRef.model_validate(r) for r in json.loads(kv.get("inputs", "[]")))
        if any(self.current_sha256(r) != r.sha256 for r in refs):
            return None
        return store.read_df(path), refs

    def save(self, name: str, key: str, params: Mapping[str, Any], frame, refs: tuple[FileRef, ...]) -> None:
        self.research.parquet_store().write(frame, self.path(name, key), metadata={
            "cache_name": name,
            "cache_key": key,
            "params": canonical_json(dict(params)),
            "inputs": json.dumps([r.model_dump() for r in refs]),
        }, overwrite=True)


