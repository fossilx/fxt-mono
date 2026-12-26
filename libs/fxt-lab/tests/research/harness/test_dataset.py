from __future__ import annotations

from datetime import UTC, datetime, timedelta

import polars as pl
import pytest

from fxtlab.research.components.features import BaselineFeatures
from fxtlab.research.components.labelers import TripleBarrierLabeler
from fxtlab.research.components.samplers import CusumSampler
from fxtlab.research.components.weightings import UniquenessWeights
from fxtlab.research.core import SymbolKey, build, preview
from fxtlab.research.harness import load_dataset, make_dataset, quote_costs

H = timedelta(hours=1)


def utc(*a):
    return datetime(*a, tzinfo=UTC)


def test_dataset_columns(ds):
    f = ds.frame
    for c in ("event_id", "t0", "t1", "side", "target", "status", "life_start", "weight", "mid_t0",
              "entry_cost", "exit_cost", "ret_24b", "baseline_time"):
        assert c in f.columns
    assert len(ds.features) == 16 and "ret_24b" in ds.signed
    assert ds.target_kind == "binary" and ds.strategy_id == "cusum_h3_follow"
    assert set(ds.configs) == {"labels", "weights", "features.baseline"}
    assert (f["baseline_time"] == f["t0"]).all()
    assert f.filter(ds.usable)["entry_cost"].null_count() == 0
    assert f.filter(ds.usable)["exit_cost"].null_count() == 0
    assert ds.describe()["labels"].sum() == len(ds)


def test_quote_costs_by_exit_type():
    bars = pl.DataFrame({"time": [utc(2020, 1, 6, h) for h in range(4)],
                         "mid_close": [100.0] * 4, "bid_close": [99.99, 99.98, 99.97, 99.96],
                         "ask_close": [100.01, 100.02, 100.03, 100.04], "spread_mean": [0.1, 0.2, 0.3, 0.4]})
    rows = pl.DataFrame({"symbol": ["X", "X"], "t0": [utc(2020, 1, 6, 1), utc(2020, 1, 6, 1)],
                         "t1": [utc(2020, 1, 6, 3), utc(2020, 1, 6, 2, 30)]})
    q = quote_costs(rows, bars)
    assert q["entry_cost"].to_list() == pytest.approx([0.01 / 100] * 2)   # close quote of the 00:00 bar
    # t1 = 03:00 is the close of the 02:00 bar -> its closing quote; 02:30 is inside it -> its mean spread
    assert q["exit_cost"].to_list() == pytest.approx([0.03 / 100, 0.15 / 100])


def test_mismatched_inputs(chain, hourly_years):
    ev, lab, w, f = chain
    other_events = preview(CusumSampler(h=2.0), bars={"1HOUR": hourly_years})
    other = preview(TripleBarrierLabeler(scan_interval=None), bars={"1HOUR": hourly_years},
                    upstream={"events": other_events})
    with pytest.raises(ValueError, match="different events"):
        make_dataset(other, w)
    with pytest.raises(ValueError, match="more than one group"):
        make_dataset(lab, w, [f, f])


def test_load_dataset_matches_previews(research, lake_source, bar_writer, hourly_years):
    data = hourly_years.filter(pl.col("time") < utc(2019, 7, 1))
    bar_writer("EURJPY", data)
    ds_key = SymbolKey(source="dukascopy", market="forex", symbol="EURJPY")
    ev = build(CusumSampler(), ds_key, research=research, source=lake_source)
    lab = build(TripleBarrierLabeler(scan_interval=None), ds_key, research=research, source=lake_source,
                upstream={"events": ev.artifact_key})
    w = build(UniquenessWeights(), ds_key, research=research, source=lake_source,
              upstream={"labels": lab.artifact_key})
    f = build(BaselineFeatures(), ds_key, research=research, source=lake_source)
    stored = load_dataset(research, lake_source, ds_key, labels=lab.artifact_key, weights=w.artifact_key,
                          features=[f.artifact_key])

    b = {"1HOUR": data}
    p_ev = preview(CusumSampler(), bars=b, dataset=ds_key)
    p_lab = preview(TripleBarrierLabeler(scan_interval=None), bars=b, dataset=ds_key, upstream={"events": p_ev})
    p_w = preview(UniquenessWeights(), bars=b, dataset=ds_key, upstream={"labels": p_lab})
    p_f = preview(BaselineFeatures(), bars=b, dataset=ds_key)
    mem = make_dataset(p_lab, p_w, [p_f], quotes=data)
    assert stored.frame.equals(mem.frame)
    assert {r: c.config_hash() for r, c in stored.configs.items()} == {
        r: c.config_hash() for r, c in mem.configs.items()}
