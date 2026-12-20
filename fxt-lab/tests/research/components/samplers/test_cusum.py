from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from fxtlab.research.components.samplers import CusumSampler
from fxtlab.research.core import Kind, SymbolKey, build, components, plan_key, read_artifact, read_meta

EURJPY = SymbolKey(source="dukascopy", market="forex", symbol="EURJPY")
COMPARE = ["t0", "direction", "price_t0", "ret", "z", "vol"]
#: research_v1's CUSUMSampler output on the same synthetic bars (see tests/fxt/research/golden/make_golden.py)
GOLDEN = Path(__file__).parents[2] / "golden"


def v2_events(research, lake_source, cfg: CusumSampler) -> pl.DataFrame:
    res = build(cfg, EURJPY, research=research, source=lake_source)
    df, _ = read_artifact(research, Kind.SAMPLER, res.artifact_key, EURJPY)
    return df


# --- registration ----------------------------------------------------------------------------


def test_registered_with_v1_defaults():
    assert CusumSampler.typeid() == "sampler/cusum@1"
    assert components.get("sampler", "cusum") is CusumSampler
    cfg = CusumSampler()
    assert (cfg.h, cfg.vol_span, cfg.vol_warmup, cfg.price) == (3.0, 24, 24, "mid_close")  # v1's defaults
    assert cfg.label() == "cusum_h3" and CusumSampler(h=2.5).label() == "cusum_h2.5"


def test_catalog_entry():
    entry = next(e for e in components.catalog("sampler") if e["typeid"] == "sampler/cusum@1")
    assert entry["implemented"]
    assert entry["requires"][0]["role"] == "bars_1HOUR"
    assert entry["requires"][0]["columns"] == ("time", "mid_close")
    assert entry["params"]["properties"]["h"]["exclusiveMinimum"] == 0
    assert entry["contract"]["name"] == "events"


def test_unknown_interval_rejected():
    with pytest.raises(ValueError, match="unknown bar interval"):
        CusumSampler(interval="4HOUR")


# --- parity with v1 --------------------------------------------------------------------------


@pytest.mark.parametrize(("golden", "params"), [
    ("default", {}), ("h2", {"h": 2.0}), ("h4_span12_warm6", {"h": 4.0, "vol_span": 12, "vol_warmup": 6})])
def test_parity_with_v1(research, lake_source, bar_writer, eurjpy_bars, golden, params):
    bar_writer("EURJPY", eurjpy_bars)
    v2 = v2_events(research, lake_source, CusumSampler(**params))
    v1 = pl.read_parquet(GOLDEN / f"cusum_{golden}.parquet")
    assert v2.height == v1.height > 0
    assert v2.select(COMPARE).equals(v1.select(COMPARE))


# --- contract and identity -------------------------------------------------------------------


def test_events_columns_ids_and_years(research, lake_source, bar_writer, eurjpy_bars):
    bar_writer("EURJPY", eurjpy_bars)
    cfg = CusumSampler()
    res = build(cfg, EURJPY, research=research, source=lake_source)
    df, _ = read_artifact(research, Kind.SAMPLER, res.artifact_key, EURJPY)
    assert df.columns == ["event_id", "symbol", "t0", "direction", "price_t0", "ret", "z", "vol"]
    assert (df["symbol"] == "EURJPY").all()
    t0 = df["t0"][0]
    expected = hashlib.sha256(f"{cfg.config_hash()}|EURJPY|{t0.isoformat()}".encode()).hexdigest()[:16]
    assert df["event_id"][0] == expected
    metas = [read_meta(research, p) for p in res.paths]
    assert [m.year for m in metas] == [2019, 2020]
    assert all(m.passed for m in metas)
    assert metas[0].input_keys == {"bars_1HOUR": "bars/1HOUR@BarsMeta@1"}
    assert {r.root for r in metas[0].inputs} == {"lake"} and len(metas[0].inputs) == 2


def test_year_without_events_still_gets_a_file(research, lake_source, bar_writer, eurjpy_bars):
    bar_writer("EURJPY", eurjpy_bars)
    res = build(CusumSampler(h=1e6), EURJPY, research=research, source=lake_source)
    assert res.rows == 0
    assert sorted(read_meta(research, p).year for p in res.paths) == [2019, 2020]


def test_point_in_time(research, lake_source, bar_writer, bar_maker):
    """ Changing the future never changes past events. """
    full = bar_maker(datetime(2020, 1, 6, tzinfo=UTC), 1200, seed=11)
    cut = full["time"][800]
    bar_writer("EURJPY", full.filter(pl.col("time") < cut))
    short = v2_events(research, lake_source, CusumSampler())

    altered_future = pl.concat([
        full.filter(pl.col("time") < cut),
        full.filter(pl.col("time") >= cut).with_columns(pl.col("mid_close") * 1.03),
    ])
    bar_writer("EURJPY", altered_future)
    long = v2_events(research, lake_source, CusumSampler())  # same key, rebuilt (inputs changed)

    last_close = cut  # the last short-run bar opens before `cut`, so it closes at or before it
    past = long.filter(pl.col("t0") <= last_close)
    assert short.height > 0
    assert past.select(COMPARE).equals(short.select(COMPARE))


def test_extending_bars_keeps_the_key(research, lake_source, bar_writer, bar_maker):
    full = bar_maker(datetime(2020, 1, 6, tzinfo=UTC), 1200, seed=5)
    bar_writer("EURJPY", full.head(700))
    first = build(CusumSampler(), EURJPY, research=research, source=lake_source)
    assert plan_key(CusumSampler(), lake_source) == first.artifact_key

    bar_writer("EURJPY", full)
    again = build(CusumSampler(), EURJPY, research=research, source=lake_source)
    assert again.artifact_key == first.artifact_key
    assert again.status == "rebuilt" and again.rows > first.rows
    assert [r.path.endswith("EURJPY-2020.parquet") for r in again.stale] == [True]

    reused = build(CusumSampler(), EURJPY, research=research, source=lake_source)
    assert reused.status == "reused"


def test_parameters_change_the_key(lake_source):
    assert plan_key(CusumSampler(h=3), lake_source) != plan_key(CusumSampler(h=2), lake_source)
    assert plan_key(CusumSampler(h=3), lake_source) == plan_key(CusumSampler(h=3.0), lake_source)
