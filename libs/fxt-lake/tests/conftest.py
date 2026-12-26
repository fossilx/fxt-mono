"""
Fixtures for fxtlake tests: a namespaced ParquetStore + meta IO that don't
need the project settings, and helpers that write files in the OLD format.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from fxtlake.core.io.parquet_store import ParquetStore, ParquetStoreSettings
from fxtlake.core.versioned import VersionedModelIO
from fxtlake.models import DATA_MODELS

#! real footers, copied from AUDCAD files (2013-01-01 daily, 2013 consolidated)
OLD_DOWNLOADED_JSON = """{
  "other": {"status": "success"},
  "dataset": {"source": {"id": "dukascopy", "method": "dukascopy-python"},
              "symbol": "AUD/CAD", "interval": "TICK", "market": "forex"},
  "start": "2013-01-01T00:00:00Z",
  "end": "2013-01-02T00:00:00Z",
  "created_at": "2026-11-22T07:42:38.180968-05:00"
}"""

OLD_CONSOLIDATED_JSON = """{
  "other": {},
  "dataset": {"source": {"id": "dukascopy", "method": "dukascopy-python"},
              "symbol": "AUD/CAD", "interval": "TICK", "market": "forex"},
  "start": "2013-01-01T00:00:00Z",
  "end": "2014-01-01T00:00:00Z",
  "created_at": "2026-11-22T12:16:02.422249-05:00",
  "consolidation_tests": [
    {"id": "check-manifest", "status": "passed", "reason": null, "values": {}}
  ]
}"""

MANIFEST_DDL = """
CREATE TABLE financial_files (
    dataset TEXT, id TEXT, path TEXT, status TEXT, rows INTEGER, algo TEXT,
    digest TEXT, size INTEGER, error TEXT, ingested_at TEXT, first_ts TEXT, last_ts TEXT,
    PRIMARY KEY (dataset, id)
)"""


@pytest.fixture
def store() -> ParquetStore:
    return ParquetStore(settings=ParquetStoreSettings(namespace="fxt-data"))


@pytest.fixture
def meta_io(store: ParquetStore) -> VersionedModelIO:
    return VersionedModelIO(DATA_MODELS, store)


def tick_frame(n: int = 5) -> pl.DataFrame:
    t0 = datetime(2013, 1, 1, tzinfo=UTC)
    return pl.DataFrame({
        "dtime": pl.datetime_range(t0, t0 + pl.duration(seconds=n - 1), "1s",
                                   time_unit="ms", time_zone="UTC", eager=True),
        "bidPrice": [1.0 + i / 1e4 for i in range(n)],
        "askPrice": [1.0001 + i / 1e4 for i in range(n)],
        "bidVolume": [1.5] * n,
        "askVolume": [2.5] * n,
    })


def write_old_daily(store: ParquetStore, path: Path, df: pl.DataFrame,
                    json: str = OLD_DOWNLOADED_JSON, *, manifest: bool = True) -> Path:
    """ A daily file + manifest row exactly like the old downloader wrote them. """
    store.write(df, path, metadata={"type": "DownloadedDataMeta@1", "json": json})
    if manifest:
        db = path.parent / "manifest.db"
        con = sqlite3.connect(db)
        with con:
            con.execute(MANIFEST_DDL.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS"))
            con.execute(
                "INSERT INTO financial_files (dataset, id, path, status, rows, algo, digest, size)"
                " VALUES (?, ?, ?, 'success', ?, 'sha256', 'olddigest', 1)",
                ("dukascopy/AUD/CAD/TICK", path.stem[-10:], path.name, df.height),
            )
        con.close()
    return path

#!================================================================================(80)
#! from the old tests/conftest.py: fake_downloads, small_lake, pairs_lake
#!--------------------------------------------------------------------------------(80)
def day_ticks(day: date, n: int = 4) -> pl.DataFrame:
    """ n ticks, one per second from 01:00 UTC; exactly fxtlake.schemas.TICK_CORE. """
    t0 = datetime(day.year, day.month, day.day, 1, tzinfo=UTC)
    return pl.DataFrame({
        "dtime": pl.datetime_range(t0, t0 + timedelta(seconds=n - 1), "1s",
                                   time_unit="ms", time_zone="UTC", eager=True),
        "bidPrice": [1.0 + i / 1e4 for i in range(n)],
        "askPrice": [1.0002 + i / 1e4 for i in range(n)],
        "bidVolume": [1.5] * n,
        "askVolume": [2.5] * n,
    })


@dataclass
class FakeDownloads:
    root: Path              # the downloads root (<data>/ingest/downloads)
    meta_io: object
    ticks = staticmethod(day_ticks)

    def add_day(self, day: date, *, status: str = "success", df: pl.DataFrame | None = None,
                key=None, manifest_rows: int | None = None, meta_key=None,
                method: str = "dukascopy-python") -> None:
        """ One manifest row, plus the file for success days. """
        from fxtlake.ingest import layout
        from fxtlake.models import DatasetKey, DownloadedMeta
        key = key or DatasetKey(source="dukascopy", market="forex", symbol="AUDCAD", interval="TICK")
        folder = layout.month_dir(self.root, key, day)
        folder.mkdir(parents=True, exist_ok=True)
        name = layout.daily_filename(key, day)
        rows = None
        if status == "success":
            df = day_ticks(day) if df is None else df
            start = datetime(day.year, day.month, day.day, tzinfo=UTC)
            meta = DownloadedMeta(dataset=meta_key or key, start=start, end=start + timedelta(days=1),
                                  rows=max(df.height, 1), method=method)
            self.meta_io.write(df, folder / name, meta)          # type: ignore[attr-defined]
            rows = df.height
        con = sqlite3.connect(folder / "manifest.db")
        with con:
            con.execute(MANIFEST_DDL.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS"))
            con.execute("INSERT INTO financial_files (dataset, id, path, status, rows, algo, digest, size)"
                        " VALUES (?, ?, ?, ?, ?, 'sha256', 'x', 1)",
                        (str(key), day.isoformat(), name if status == "success" else None, status,
                         manifest_rows if manifest_rows is not None else rows))
        con.close()

    def week(self, **kw) -> None:
        """ 2013-01-01 (Tue) .. 01-06 (Sun): data Jan 1-4, Saturday has no row, Sunday empty. """
        for d in (1, 2, 3, 4):
            self.add_day(date(2013, 1, d), **kw)
        self.add_day(date(2013, 1, 6), status="empty")


@pytest.fixture
def fake_downloads(tmp_path) -> FakeDownloads:
    from fxtlake.core.io.parquet_store import ParquetStore, ParquetStoreSettings
    from fxtlake.core.versioned import VersionedModelIO
    from fxtlake.models import DATA_MODELS
    io = VersionedModelIO(DATA_MODELS, ParquetStore(settings=ParquetStoreSettings(namespace="fxt-data")))
    return FakeDownloads(root=tmp_path / "ingest/downloads", meta_io=io)


@pytest.fixture
def small_lake(tmp_path, fake_downloads):
    """ A lake with one passing raw TICK year: AUDCAD 2013 (Jan 1-4 data), built by
        the real consolidator. Returns the fxtlake.paths.Lake.
    """
    from fxtlake.ingest.consolidate import consolidate_year
    from fxtlake.models import DatasetKey
    from fxtlake.paths import Lake
    fake_downloads.week()
    key = DatasetKey(source="dukascopy", market="forex", symbol="AUDCAD", interval="TICK")
    r = consolidate_year(key, 2013, downloads=fake_downloads.root, lake_dir=tmp_path / "lake",
                         meta_io=fake_downloads.meta_io, today=date(2013, 1, 7))
    assert r.passed, r.checks
    return Lake(root=tmp_path / "lake")


@pytest.fixture
def pairs_lake(tmp_path):
    """ A lake with 1MIN bars (lake/derived, BarsMeta-stamped) for the 28 major pairs, 2013 and
        2014: two hours from Wednesday 10:00 UTC, random-walk currency values, so the pairs are
        consistent up to 0.05 bp of noise. `skip` = {pair: minutes without a bar}.
    """
    import numpy as np

    from fxtlake.custom import get_series
    from fxtlake.derived.bars import BAR_SCHEMA
    from fxtlake.models import BarsMeta, DatasetKey, InputRef, Transform, get_meta_io
    from fxtlake.paths import Lake, LakeKey

    defn = get_series("fxew8")
    lake = Lake(root=tmp_path / "lake")

    def add(years=(2013, 2014), *, minutes=120, skip=None, pairs=defn.pairs) -> Lake:
        for year in years:
            rng = np.random.default_rng(year)
            t0 = datetime(year, 1, 9, 10, tzinfo=UTC)
            times = pl.datetime_range(t0, t0 + timedelta(minutes=minutes - 1), "1m", time_unit="us", eager=True)
            v = {c: np.log(r) + np.cumsum(rng.normal(0, 1e-4, minutes)) for c, r in defn.reference.items()}
            for p in defn.pairs:
                mid = np.exp(v[p[:3]] - v[p[3:]] + rng.normal(0, 5e-6, minutes))
                if p not in pairs:
                    continue
                cols = {f"{s}_{x}": mid * (1 + d) for s, d in (("bid", -1e-5), ("ask", 1e-5), ("mid", 0.0))
                        for x in ("open", "high", "low", "close")}
                df = pl.DataFrame({"time": times, **cols, "bid_volume": 1.0, "ask_volume": 1.0, "tick_count": 3,
                                   "spread_mean": 1e-5, "spread_min": 1e-5, "spread_max": 1e-5})
                df = df.cast(dict(BAR_SCHEMA)).select(list(BAR_SCHEMA))
                if gone := (skip or {}).get(p):
                    df = df.with_row_index("i").filter(~pl.col("i").is_in(list(gone))).drop("i")
                key = LakeKey(source="dukascopy", market="forex", symbol=p, interval="1MIN", year=year)
                path = lake.derived.file(key)
                path.parent.mkdir(parents=True, exist_ok=True)
                get_meta_io().write(df, path, BarsMeta(
                    dataset=DatasetKey(source="dukascopy", market="forex", symbol=p, interval="1MIN"),
                    start=datetime(year, 1, 1, tzinfo=UTC), end=datetime(year + 1, 1, 1, tzinfo=UTC),
                    inputs=(InputRef(path="raw/fake", typeid="RawMeta@1", sha256="0"),),
                    transform=Transform(name="ticks_to_bars", version=1), rows=df.height), overwrite=True)
        return lake
    return add
