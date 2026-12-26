from __future__ import annotations

import polars as pl
import pytest

from fxtlake.core.io.hash_cache import sha256_uncached
from fxtlab.research.core import Bars, SymbolKey, Ticks
from fxtlab.research.sources import LakeDataError, LakeSource

EURJPY = SymbolKey(source="dukascopy", market="forex", symbol="EURJPY")


def test_data_id_is_the_format_not_the_coverage(lake_source):
    assert lake_source.data_id(Bars("1HOUR", ("time", "mid_close"))) == "bars/1HOUR@BarsMeta@1"
    assert lake_source.data_id(Bars("1MIN", ("time",))) == "bars/1MIN@BarsMeta@1"
    with pytest.raises(ValueError, match="unknown bar interval"):
        lake_source.data_id(Bars("4HOUR", ("time",)))
    with pytest.raises(NotImplementedError):
        lake_source.data_id(Ticks())


def test_load_reads_every_year_and_only_requested_columns(lake_source, bar_writer, eurjpy_bars):
    paths = bar_writer("EURJPY", eurjpy_bars)
    loaded = lake_source.load(Bars("1HOUR", ("mid_close",)), EURJPY)
    assert loaded.frame.columns == ["time", "mid_close"]  # the time column is always included
    assert loaded.frame.height == eurjpy_bars.height
    assert loaded.frame["time"].is_sorted()
    assert [r.path for r in loaded.files] == [
        "derived/source=dukascopy/market=forex/symbol=EURJPY/interval=1HOUR/year=2019/EURJPY-2019.parquet",
        "derived/source=dukascopy/market=forex/symbol=EURJPY/interval=1HOUR/year=2020/EURJPY-2020.parquet",
    ]
    assert {r.typeid for r in loaded.files} == {"BarsMeta@1"}
    assert loaded.files[0].sha256 == sha256_uncached(paths[0])


def test_other_symbols_load_through_the_declaration(lake_source, bar_writer, bar_maker, eurjpy_bars):
    from datetime import UTC, datetime
    bar_writer("EURJPY", eurjpy_bars)
    bar_writer("USDJPY", bar_maker(datetime(2020, 1, 6, tzinfo=UTC), 100, seed=3))
    loaded = lake_source.load(Bars("1HOUR", ("mid_close",), symbol="USDJPY"), EURJPY)
    assert loaded.frame.height == 100
    assert all("symbol=USDJPY" in r.path for r in loaded.files)


def test_missing_data_is_an_error(lake_source):
    with pytest.raises(LakeDataError, match="no 1HOUR bars"):
        lake_source.load(Bars("1HOUR", ("mid_close",)), EURJPY)


def test_failed_bar_files_are_refused(lake_source, bar_writer, eurjpy_bars):
    bar_writer("EURJPY", eurjpy_bars, failed=True)
    with pytest.raises(LakeDataError, match="failed its checks"):
        lake_source.load(Bars("1HOUR", ("mid_close",)), EURJPY)


def test_files_without_bars_meta_are_refused(lake, lake_source, eurjpy_bars):
    from fxtlake.paths import LakeKey
    key = LakeKey(source="dukascopy", market="forex", symbol="EURJPY", interval="1HOUR", year=2020)
    path = lake.derived.file(key)
    path.parent.mkdir(parents=True)
    eurjpy_bars.write_parquet(path)  # no footer metadata
    with pytest.raises(LakeDataError, match="not a BarsMeta@1 file"):
        lake_source.load(Bars("1HOUR", ("mid_close",)), EURJPY)


def test_sha256_tracks_the_current_file(lake_source, bar_writer, eurjpy_bars):
    bar_writer("EURJPY", eurjpy_bars)
    ref = lake_source.load(Bars("1HOUR", ("mid_close",)), EURJPY).files[-1]
    assert lake_source.sha256(ref) == ref.sha256
    bar_writer("EURJPY", eurjpy_bars.with_columns(pl.col("mid_close") * 1.0001))
    assert lake_source.sha256(ref) not in (None, ref.sha256)
    assert lake_source.sha256(ref.model_copy(update={"path": "derived/gone.parquet"})) is None


def test_failed_checks_can_be_allowed_explicitly(lake, lake_source, bar_writer, eurjpy_bars):
    bar_writer("EURJPY", eurjpy_bars, failed=True)
    lenient = LakeSource(lake, store=lake_source.store, hasher=sha256_uncached, require_passed=False)
    assert lenient.load(Bars("1HOUR", ("mid_close",)), EURJPY).frame.height == eurjpy_bars.height
