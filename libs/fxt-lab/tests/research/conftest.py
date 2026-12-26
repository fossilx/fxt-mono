#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
Shared fixtures for fxtlab.research: a ParquetStore with a test namespace, a
research root, and a tiny synthetic lake whose bar files carry real BarsMeta
footers (so LakeSource reads them exactly as it reads the real lake).
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from fxtlake.core.io.hash_cache import sha256_uncached
from fxtlake.core.io.parquet_store import ParquetStore, ParquetStoreSettings
from fxtlake.core.versioned import VersionedModelIO
from fxtlake.models import DATA_MODELS, BarsMeta, CheckRecord, DatasetKey, InputRef, Transform
from fxtlake.paths import Lake, LakeKey
from fxtlab.research.core import Research, SymbolKey
from fxtlab.research.sources import LakeSource

TEST_STORE = ParquetStore(settings=ParquetStoreSettings(namespace="fxt-test"))
EURJPY = SymbolKey(source="dukascopy", market="forex", symbol="EURJPY")


def make_hourly_bars(start: datetime, hours: int, seed: int = 7, vol: float = 0.0008) -> pl.DataFrame:
    """ Random-walk hourly bars (open-time stamps), weekends left out like real FX. """
    rng = random.Random(seed)
    times, closes, p = [], [], 120.0
    t = start
    while len(times) < hours:
        if t.weekday() < 5:
            p *= math.exp(rng.gauss(0.0, vol) + (0.004 if rng.random() < 0.01 else 0.0))
            times.append(t)
            closes.append(p)
        t += timedelta(hours=1)
    return pl.DataFrame({
        "time": pl.Series(times, dtype=pl.Datetime("us", "UTC")),
        "mid_close": closes,
        "bid_close": [c - 0.004 for c in closes],
    })


def write_bars(lake: Lake, symbol: str, bars: pl.DataFrame, *, interval: str = "1HOUR",
               failed: bool = False) -> list[Path]:
    """ One yearly derived file per year in `bars`, each stamped with BarsMeta. """
    io = VersionedModelIO(DATA_MODELS, TEST_STORE)
    paths = []
    for (year,), part in bars.group_by(pl.col("time").dt.year(), maintain_order=True):
        key = LakeKey(source="dukascopy", market="forex", symbol=symbol, interval=interval, year=year)
        path = lake.derived.file(key)
        checks = (CheckRecord(name="bars: time unique", status="fail" if failed else "pass"),)
        meta = BarsMeta(
            dataset=DatasetKey(source="dukascopy", market="forex", symbol=symbol, interval=interval),
            start=datetime(year, 1, 1, tzinfo=UTC), end=datetime(year + 1, 1, 1, tzinfo=UTC),
            inputs=(InputRef(path=f"raw/{symbol}-{year}.parquet", typeid="RawMeta@1", sha256="0" * 64),),
            transform=Transform(name="resample_bars", version=1),
            checks=checks, rows=part.height,
        )
        io.write(part, path, meta)
        paths.append(path)
    return paths


@pytest.fixture
def research(tmp_path) -> Research:
    return Research(tmp_path / "research", store=TEST_STORE, hasher=sha256_uncached)


@pytest.fixture
def lake(tmp_path) -> Lake:
    return Lake(root=tmp_path / "lake")


@pytest.fixture
def lake_source(lake) -> LakeSource:
    return LakeSource(lake, store=TEST_STORE, hasher=sha256_uncached)


@pytest.fixture
def eurjpy_bars() -> pl.DataFrame:
    # mid-Nov 2019 → Feb 2020: crosses a year boundary, ~1,500 bars
    return make_hourly_bars(datetime(2019, 11, 18, tzinfo=UTC), 1500)


@pytest.fixture
def bar_maker():
    """ `make_hourly_bars` as a fixture (tests run with --import-mode=importlib). """
    return make_hourly_bars


@pytest.fixture
def bar_writer(lake):
    """ `write_bars` bound to the test lake. """
    def write(symbol: str, bars: pl.DataFrame, **kw) -> list[Path]:
        return write_bars(lake, symbol, bars, **kw)
    return write


def make_minute_and_hourly(start: datetime, hours: int, seed: int = 21, vol: float = 0.00012
                           ) -> tuple[pl.DataFrame, pl.DataFrame]:
    """ Random-walk 1MIN bars (weekdays) and the 1HOUR bars resampled from them,
        both with mid OHLC (open-time stamps). Occasional jumps make gap exits happen. """
    rng = random.Random(seed)
    rows, p = [], 120.0
    t = start
    hours_done = 0
    while hours_done < hours:
        if t.weekday() < 5:
            for m in range(60):
                o = p * math.exp(0.0015 * rng.choice((-1, 1))) if rng.random() < 0.0008 else p
                path = [o * math.exp(rng.gauss(0.0, vol)) for _ in range(3)]
                c = path[-1]
                rows.append((t + timedelta(minutes=m), o, max(o, *path), min(o, *path), c))
                p = c
            hours_done += 1
        t += timedelta(hours=1)
    minute = pl.DataFrame(rows, schema={"time": pl.Datetime("us", "UTC"), "mid_open": pl.Float64,
                                        "mid_high": pl.Float64, "mid_low": pl.Float64,
                                        "mid_close": pl.Float64}, orient="row")
    hourly = (minute.group_by_dynamic("time", every="1h")
              .agg(pl.col("mid_open").first(), pl.col("mid_high").max(), pl.col("mid_low").min(),
                   pl.col("mid_close").last()))
    return minute, hourly


@pytest.fixture
def minute_hourly():
    """ ~2 months of weekday 1MIN bars across a year boundary, plus their 1HOUR bars. """
    return make_minute_and_hourly(datetime(2019, 11, 25, tzinfo=UTC), 1000)


def make_hourly_ohlc(start: datetime, hours: int, seed: int = 5, vol: float = 0.0012) -> pl.DataFrame:
    """ Weekday hourly bars with everything the harness reads: mid OHLC, bid/ask close,
        spread_mean, tick_count (open-time stamps). """
    rng = random.Random(seed)
    rows, p, t = [], 120.0, start
    while len(rows) < hours:
        if t.weekday() < 5:
            o = p
            path = [o * math.exp(rng.gauss(0.0, vol / 2)) for _ in range(4)]
            c = path[-1]
            spread = 0.008 * (1 + 0.5 * rng.random())
            rows.append((t, o, max(o, *path), min(o, *path), c, c - spread / 2, c + spread / 2,
                         spread * (0.9 + 0.2 * rng.random()), 150 + int(rng.random() * 200)))
            p = c
        t += timedelta(hours=1)
    return pl.DataFrame(rows, orient="row", schema={
        "time": pl.Datetime("us", "UTC"), "mid_open": pl.Float64, "mid_high": pl.Float64,
        "mid_low": pl.Float64, "mid_close": pl.Float64, "bid_close": pl.Float64, "ask_close": pl.Float64,
        "spread_mean": pl.Float64, "tick_count": pl.UInt32})


@pytest.fixture(scope="session")
def hourly_years():
    """ ~4 years of weekday hourly OHLC + quotes (2018–2021). """
    return make_hourly_ohlc(datetime(2018, 1, 1, tzinfo=UTC), 4 * 52 * 5 * 24)


@pytest.fixture(scope="session")
def ohlc_maker():
    """ `make_hourly_ohlc` as a fixture. """
    return make_hourly_ohlc
