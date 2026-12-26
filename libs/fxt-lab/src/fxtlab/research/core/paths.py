#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.core.paths`

Where artifacts live under a research root (component contract spec §4.2, §6.3),
built on `fxtlake.core.io.partitioned`:

    <root>/<kind>/key=<artifact key>/source=…/market=…/symbol=…/year=…/SYMBOL-YYYY.parquet
    <root>/<kind>/key=<artifact key>/source=…/market=…/symbol=…/SYMBOL.parquet   (not by year)
    <root>/<kind>/_cache/<name>/key=<cache key>/source=…/market=…/symbol=…/…

`Research` only builds paths and carries the IO it needs (ParquetStore, file
hasher). It doesn't decide where the root is: a group's common scope, a project
scope or anything else can hold one (`Research(scope.data / "research")`).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from fxtlake.core.io.partitioned import PartitionedDir, PartitionKey

from .hashing import is_hash
from .kinds import Kind
from .meta import SymbolKey

if TYPE_CHECKING:
    from fxtlake.core.io.parquet_store import ParquetStore

__all__ = ["ArtifactFileKey", "ArtifactYearKey", "Research"]

HASH_CACHE_NAME = ".sha256-cache.db"


class ArtifactYearKey(PartitionKey):
    """ One yearly file of one artifact for one symbol. """
    FILE_GLOB: ClassVar[str] = "*.parquet"

    key:    str
    source: str
    market: str
    symbol: str
    year:   int

    @property
    def filename(self) -> str:
        return f"{self.symbol}-{self.year}.parquet"


class ArtifactFileKey(PartitionKey):
    """ The single file of an artifact that isn't split by year (e.g. weights). """
    FILE_GLOB: ClassVar[str] = "*.parquet"

    key:    str
    source: str
    market: str
    symbol: str

    @property
    def filename(self) -> str:
        return f"{self.symbol}.parquet"


@dataclass(frozen=True)
class Research:
    root: Path
    #: ParquetStore for reading/writing files + footer metadata (default: the project's)
    store: ParquetStore | None = field(default=None, compare=False, repr=False)
    #: sha256 of a file (default: a HashCache at <root>/.sha256-cache.db)
    hasher: Callable[[Path], str] | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root))

    #! ---- IO -------------------------------------------------------------------
    def parquet_store(self) -> ParquetStore:
        if self.store is not None:
            return self.store
        from fxtlake.services import get_parquet_store      # lazy: needs the project settings
        return get_parquet_store()

    def sha256(self, path: Path) -> str:
        if self.hasher is not None:
            return self.hasher(path)
        from fxtlake.core.io.hash_cache import HashCache
        return HashCache(self.root.resolve() / HASH_CACHE_NAME).sha256(path)

    #! ---- layout ---------------------------------------------------------------
    def kind_dir(self, kind: Kind) -> Path:
        if not kind.is_stage:
            raise ValueError(f"{kind} isn't a stage kind; it has no research folder")
        return self.root / kind.value

    def yearly(self, kind: Kind) -> PartitionedDir[ArtifactYearKey]:
        return PartitionedDir(self.kind_dir(kind), ArtifactYearKey)

    def single(self, kind: Kind) -> PartitionedDir[ArtifactFileKey]:
        return PartitionedDir(self.kind_dir(kind), ArtifactFileKey)

    def file_path(self, kind: Kind, key: str, ds: SymbolKey, year: int | None) -> Path:
        _check_key(key)
        parts = {"key": key, "source": ds.source, "market": ds.market, "symbol": ds.symbol}
        if year is None:
            return self.single(kind).file(ArtifactFileKey(**parts))
        return self.yearly(kind).file(ArtifactYearKey(**parts, year=year))

    def key_dir(self, kind: Kind, key: str) -> Path:
        _check_key(key)
        return self.kind_dir(kind) / f"key={key}"

    def cache_dir(self, kind: Kind, name: str, key: str, ds: SymbolKey) -> Path:
        _check_key(key)
        return (self.kind_dir(kind) / "_cache" / name / f"key={key}" / f"source={ds.source}"
                / f"market={ds.market}" / f"symbol={ds.symbol}")

    #! ---- discovery ------------------------------------------------------------
    def files(self, kind: Kind, key: str, ds: SymbolKey | None = None) -> list[Path]:
        """ Every artifact file under a key (optionally one dataset), sorted;
            yearly and single files both. """
        _check_key(key)
        filters: dict[str, str] = {"key": key}
        if ds is not None:
            filters |= {"source": ds.source, "market": ds.market, "symbol": ds.symbol}
        found = [p for _, p in self.yearly(kind).scan(**filters)]
        found += [p for _, p in self.single(kind).scan(**filters)]
        return sorted(found)

    def keys(self, kind: Kind) -> list[str]:
        d = self.kind_dir(kind)
        if not d.exists():
            return []
        return sorted(p.name.removeprefix("key=") for p in d.iterdir()
                      if p.is_dir() and p.name.startswith("key="))

    def relative(self, path: Path) -> str:
        return Path(path).relative_to(self.root).as_posix()


def _check_key(key: str) -> None:
    if not is_hash(key):
        raise ValueError(f"not an artifact key: {key!r}")


