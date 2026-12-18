#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlake.paths`

Paths for the data lake, built on `fxtlake.core.io.partitioned`.

    lake/
    ├── raw/        PartitionedDir[LakeKey]   source of truth (data from broker/source)
    ├── derived/    PartitionedDir[LakeKey]   deterministic transforms of raw
    ╰── custom/     PartitionedDir[CustomKey] our own named series (fxtlake.custom)

    lake = Lake(root=...)
    lake.raw.path(source="dukascopy", market="forex")         a dir (must exist by default)
    lake.derived.file(key)                                    the file for a full LakeKey
    lake.raw.scan(symbol="EURJPY", interval="TICK")           [(LakeKey, Path), ...]
    lake.layer(LakeType.RAW)                                  same as lake.raw
    lake.custom.scan(series="fxew8", symbol="EUR")            [(CustomKey, Path), ...]

The same layout works anywhere: `Lake(root=runs/<group>/<project>/data/lake)` is
a project's own lake, so a dataset built there can be moved to the main lake.

TODO: rename Lake to something else? LakePaths? or something like that
"""


#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict
import polars as pl

from fxtlake.core.io.partitioned import PartitionedDir, PartitionKey, PartitionNotFound

__all__ = ["CustomKey", "Lake", "LakeKey", "LakeType", "PartitionNotFound"]


class LakeType(StrEnum):
    RAW = "raw"            # source of truth (data from broker/source)
    DERIVED = "derived"    # deterministic transforms of raw, one correct answer
    CUSTOM = "custom"      # our own series: a fixed, named definition, from any number of symbols
    #! anything whose parameters are still a choice (features, events, labels,
    #! weights, experimental series) is keyed by its own PartitionKey (e.g. with a config level) and
    #! lives in a research scope: see fxt.research.scopes


class LakeKey(PartitionKey):
    """ One yearly file of one dataset: source/market/symbol/interval/year. """
    FILE_GLOB: ClassVar[str] = "*.parquet"

    source:   str
    market:   str
    symbol:   str
    interval: str
    year:     int

    @property
    def filename(self) -> str:
        return f"{self.symbol}-{self.year}.parquet"


class CustomKey(PartitionKey):
    """ One yearly file of one custom series: series/source/symbol/interval/year.

        `series` names the definition (fxtlake.custom.SERIES), so `symbol` only has
        to be unique within it ("EUR" in fxew8). `source` is whose data it was built
        from. The file name repeats the series, so a copied file stays identifiable.
    """
    FILE_GLOB: ClassVar[str] = "*.parquet"

    series:   str
    source:   str
    symbol:   str
    interval: str
    year:     int

    @property
    def filename(self) -> str:
        return f"{self.series}-{self.symbol}-{self.year}.parquet"


#: key model per layer
LAYER_KEYS: dict[LakeType, type[PartitionKey]] = {
    LakeType.RAW: LakeKey, LakeType.DERIVED: LakeKey, LakeType.CUSTOM: CustomKey,
}


#!================================================================================(80)
#! main
#!--------------------------------------------------------------------------------(80)
class Lake(BaseModel):
    """
        lake/raw
            the source of truth (aka data from broker/source)
        lake/derived
            holds deterministic transforms of raw that have one correct answer

        lake/custom
            our own series with a settled, named definition (see fxtlake.custom)

        Anything whose parameters are still a choice (features, events, labels,
        weights) is keyed by a config hash and lives in a research scope
        (runs/<group>/.../data/), never in the main lake.
    """
    model_config = ConfigDict(frozen=True)
    root: Path

    def layer(self, laketype: LakeType | str) -> PartitionedDir[Any]:
        """ raw/, derived/ or custom/ as a partitioned dir. """
        lt = LakeType(laketype)                                          # ValueError on a bad type
        return PartitionedDir(self.root / lt, LAYER_KEYS[lt])

    @property
    def raw(self) -> PartitionedDir[LakeKey]:
        return self.layer(LakeType.RAW)

    @property
    def derived(self) -> PartitionedDir[LakeKey]:
        return self.layer(LakeType.DERIVED)

    @property
    def custom(self) -> PartitionedDir[CustomKey]:
        return self.layer(LakeType.CUSTOM)

    def key_of(self, path: Path | str) -> tuple[LakeType, LakeKey | CustomKey]:
        """ (layer, key) of a file anywhere in this lake. """
        rel = Path(path).relative_to(self.root)
        lt = LakeType(rel.parts[0])
        return lt, LAYER_KEYS[lt].from_path(rel)                         # type: ignore[return-value]


    def scan_lf(self, laketype: LakeType | str, *, keys: bool = True,
                **filters: Any) -> pl.LazyFrame:
        """ Lazy frame over every file `layer(laketype).scan(**filters)` finds.
            Partition values come from the layer's key (not hive parsing), so files
            that also carry e.g. a `symbol`/`year` column don't clash.
            keys=False leaves the partition columns off. """
        found = self.layer(laketype).scan(**filters)
        if not found:
            raise PartitionNotFound(f"no {LakeType(laketype)} files for {filters}")
        frames = []
        for key, path in found:
            lf = pl.scan_parquet(path, hive_partitioning=False)
            if keys:
                lf = lf.with_columns(
                    pl.lit(v, dtype=pl.Int32 if isinstance(v, int) else pl.String).alias(k)
                    for k, v in key.model_dump().items()
                )
            frames.append(lf)
        return pl.concat(frames, how="vertical")

    def scan_df(self, laketype: LakeType | str, *, keys: bool = True,
                **filters: Any) -> pl.DataFrame:
        """ `scan_lf(...).collect()`. """
        return self.scan_lf(laketype, keys=keys, **filters).collect()


#

#!================================================================================(80)
#! gogogogog
#!--------------------------------------------------------------------------------(80)
if __name__ == "__main__":
    from rich import print
    from rich.panel import Panel
    from rich.pretty import pprint

    from fxtlake.services import get_lake, get_settings

    lake = get_lake()

    def _exists_str(p: Path) -> str:
        return "[green]exists[/]" if p.exists() else "[red]doesnt exist[/]"

    def summary():
        values = {"source": "dukascopy", "market": "forex", "symbol": "EURJPY",
                  "interval": "TICK", "year": 2015}
        names = LakeKey.partitions()
        for ty in (LakeType.RAW, LakeType.DERIVED):
            lines = []
            for i in range(1, len(names) + 1):
                p = lake.layer(ty).path(must_exist=False, **{k: values[k] for k in names[:i]})
                lines.append(f" - {p} ~ {_exists_str(p)}")
            print(Panel("\n".join(lines), title=f"[bold cyan]{ty}", title_align="left"))

    summary()
    pprint(get_settings())
    #pprint(lake.raw.scan(interval="TICK"))
