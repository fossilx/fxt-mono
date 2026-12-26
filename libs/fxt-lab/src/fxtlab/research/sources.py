#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.sources`

`LakeSource`: the `DataSource` the builder uses to reach lake data
(component contract spec §4, §4.3, §5).

    source = LakeSource(get_lake())
    build(CusumSampler(), SymbolKey(source="dukascopy", market="forex", symbol="EURJPY"),
          research=research, source=source)

- `data_id(Bars("1HOUR", ...))` = `"bars/1HOUR@BarsMeta@1"`: the bar *format*
  (interval + the metadata model, which pins the conventions: open-time stamps,
  empty bars omitted). Never the date coverage, so adding a year of bars keeps
  every artifact key (§4.3).
- `load` reads every yearly derived file of the symbol, only the requested
  columns. Files whose metadata isn't the expected model, or whose checks
  failed, are refused (BarsMeta's rule: downstream code refuses failed files).
- `sha256` gives a lake file's current hash for the staleness check, through
  the lake's HashCache (the same one the derived jobs use).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import polars as pl

from fxtlake.core.versioned import VersionedModelIO
from fxtlake.derived.bars import INTERVALS
from fxtlake.models import DATA_MODELS, BarsMeta
from fxtlake.paths import Lake
from fxtlake.schemas import BAR_TIME

from .core.inputs import Bars, InputDecl, Loaded
from .core.meta import FileRef, SymbolKey

if TYPE_CHECKING:
    from fxtlake.core.io.parquet_store import ParquetStore

__all__ = ["LakeDataError", "LakeSource"]




#!================================================================================(80)
#! data lake
#!--------------------------------------------------------------------------------(80)
class LakeDataError(RuntimeError):
    """ Lake data a build needs is missing, of the wrong format, or failed its checks. """


@dataclass(frozen=True)
class LakeSource:
    lake: Lake
    #: ParquetStore for the lake's footer metadata (default: the project's)
    store: ParquetStore | None = field(default=None, repr=False)
    #: sha256 of a lake file (default: the lake's HashCache)
    hasher: Callable[[Path], str] | None = field(default=None, repr=False)
    #: refuse bar files whose recorded checks failed
    require_passed: bool = True

    #! ---- plumbing -------------------------------------------------------------
    def _store(self) -> ParquetStore:
        if self.store is not None:
            return self.store
        from fxtlake.services import get_parquet_store       # lazy: needs the project settings
        return get_parquet_store()

    def _sha256(self, path: Path) -> str:
        if self.hasher is not None:
            return self.hasher(path)
        from fxtlake.derived.jobs import hash_cache
        return hash_cache(self.lake.root).sha256(path)

    #! ---- DataSource -----------------------------------------------------------
    def data_id(self, decl: InputDecl) -> str:
        if isinstance(decl, Bars):
            if decl.interval not in INTERVALS:
                raise ValueError(f"unknown bar interval {decl.interval!r}; known: {', '.join(INTERVALS)}")
            return f"bars/{decl.interval}@{BarsMeta.get_id()}"
        raise NotImplementedError(f"LakeSource doesn't serve {type(decl).__name__} inputs yet")

    def load(self, decl: InputDecl, ds: SymbolKey) -> Loaded:
        if not isinstance(decl, Bars):
            raise NotImplementedError(f"LakeSource doesn't serve {type(decl).__name__} inputs yet")
        symbol = decl.symbol or ds.symbol
        found = self.lake.derived.scan(source=ds.source, market=ds.market, symbol=symbol,
                                       interval=decl.interval)
        if not found:
            raise LakeDataError(f"no {decl.interval} bars for {ds.source}/{ds.market}/{symbol}")

        io = VersionedModelIO(DATA_MODELS, self._store())
        columns = list(dict.fromkeys((BAR_TIME, *decl.columns)))
        frames, refs = [], []
        for _, path in found:
            try:
                meta = io.read_meta_as(path, BarsMeta)
            except Exception as exc:
                raise LakeDataError(f"{path}: not a {BarsMeta.get_id()} file ({exc})") from exc
            if self.require_passed and not meta.passed:
                bad = ", ".join(c.name for c in meta.failed_checks)
                raise LakeDataError(f"{path}: bar file failed its checks ({bad}); rebuild it first")
            frames.append(pl.read_parquet(path, columns=columns, hive_partitioning=False))
            refs.append(FileRef(root="lake", path=path.relative_to(self.lake.root).as_posix(),
                                sha256=self._sha256(path), typeid=meta.get_id()))

        bars = pl.concat(frames, how="vertical").sort(BAR_TIME)
        if bars[BAR_TIME].n_unique() != bars.height:
            raise LakeDataError(f"{symbol} {decl.interval}: duplicate bar times across yearly files")
        return Loaded(bars.select(columns), tuple(refs))

    def sha256(self, ref: FileRef) -> str | None:
        if ref.root != "lake":
            return None
        path = self.lake.root / ref.path
        return self._sha256(path) if path.exists() else None

