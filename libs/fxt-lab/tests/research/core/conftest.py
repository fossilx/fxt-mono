from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import toys  # noqa: E402  (registers the toy components once)

from fxtlake.core.io.hash_cache import sha256_uncached  # noqa: E402
from fxtlake.core.io.parquet_store import ParquetStore, ParquetStoreSettings  # noqa: E402
from fxtlab.research.core import Research  # noqa: E402

STORE = ParquetStore(settings=ParquetStoreSettings(namespace="fxt-test"))


@pytest.fixture
def research(tmp_path) -> Research:
    return Research(tmp_path / "research", store=STORE, hasher=sha256_uncached)


@pytest.fixture
def source() -> toys.MemorySource:
    src = toys.MemorySource()
    # 2020-12-30 00:00 → 2021-01-02 (crosses a year boundary)
    src.bars[("EURJPY", "1HOUR")] = toys.make_bars(datetime(2020, 12, 30), 72)
    return src


@pytest.fixture(autouse=True)
def _reset_calls():
    for k in toys.CALLS:
        toys.CALLS[k] = 0
