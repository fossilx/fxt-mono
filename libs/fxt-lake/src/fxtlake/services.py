"""
`fxtlake.services`

Singletons that need the lake settings.
"""

from __future__ import annotations

from functools import lru_cache

from fxtlake.core.io.parquet_store import ParquetStore, ParquetStoreSettings
from fxtlake.paths import Lake
from fxtlake.settings import PARQUET_NAMESPACE, get_settings

__all__ = ["get_lake", "get_parquet_store", "get_settings"]


@lru_cache
def get_parquet_store() -> ParquetStore:
    """ The ParquetStore singleton (lake namespace). """
    return ParquetStore(settings=ParquetStoreSettings(namespace=PARQUET_NAMESPACE))


@lru_cache
def get_lake() -> Lake:
    """ The Lake singleton. """
    return Lake(root=get_settings().lake)


if __name__ == "__main__":
    from rich.pretty import pprint

    pprint(get_settings())
    pprint(get_lake())
