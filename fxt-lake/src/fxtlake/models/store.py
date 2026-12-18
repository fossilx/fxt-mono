#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
store

Wires the lake registry to ParquetStore, plus lineage helpers.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import hashlib
from functools import cache
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from fxtlake.core.versioned import TYPE_KEY, MissingEnvelopeError, VersionedModelIO

from ._registry import DATA_MODELS
from .base import InputRef



#!================================================================================(80)
#! setup
#!--------------------------------------------------------------------------------(80)
if TYPE_CHECKING:
    from fxtlake.core.io.parquet_store import ParquetStore

#! Built on first use, not on import: importing the models (e.g. just to read a
#! file's meta, or in tests) shouldn't need the project settings loaded.
#! The store's namespace is fxtlake.settings.PARQUET_NAMESPACE ("fxt-data").
def get_store() -> ParquetStore:
    from fxtlake.services import get_parquet_store   # lazy: services pulls in settings
    return get_parquet_store()

@cache
def get_meta_io() -> VersionedModelIO:
    """ The lake registry bound to the project's ParquetStore. """
    return VersionedModelIO(DATA_MODELS, get_store())



#!================================================================================(80)
#! main
#!--------------------------------------------------------------------------------(80)
def sha256_file(path: Path | str) -> str:
    """
    """
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
#

def input_ref(path: Path | str, lake_root: Path | str,
              sha256: Callable[[Path], str] | None = None) -> InputRef:
    """ Lineage entry for an input file.
        `sha256`: hash function to use (e.g. a HashCache's), default: hash the file.

        Copies the input's stored type id WITHOUT parsing the model, so this
        works for files whose model isn't in this registry (e.g. raw tick
        files carrying the legacy dataprep ConsolidatedDataMeta@1).
    """
    path = Path(path)
    kv = get_store().read_meta(path)
    if TYPE_KEY not in kv:
        raise MissingEnvelopeError(f"{path}: input file has no '{TYPE_KEY}' metadata")
    rel = path.resolve().relative_to(Path(lake_root).resolve())
    return InputRef(path=rel.as_posix(), typeid=kv[TYPE_KEY], sha256=(sha256 or sha256_file)(path))
#

#!================================================================================(80)
#! gogogogog
#!--------------------------------------------------------------------------------(80)
if(__name__ == "__main__"):
    from rich import print

    print()
    print(f"hi2u ~ from [bold cyan]{Path(__file__).name}~[/]")
    print()

