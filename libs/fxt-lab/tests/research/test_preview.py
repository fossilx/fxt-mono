from __future__ import annotations

import polars as pl
import pytest

from fxtlab.research.components.features import BaselineFeatures
from fxtlab.research.components.labelers import TripleBarrierLabeler
from fxtlab.research.components.samplers import CusumSampler
from fxtlab.research.components.weightings import UniquenessWeights
from fxtlab.research.core import ComponentError, Kind, SymbolKey, build, preview, read_artifact

EURJPY = SymbolKey(source="dukascopy", market="forex", symbol="EURJPY")


@pytest.fixture
def data(minute_hourly):
    minute, hourly = minute_hourly
    hourly = hourly.with_columns(pl.lit(0.01).alias("spread_mean"), pl.lit(250, pl.UInt32).alias("tick_count"))
    return minute, hourly


def test_chain_in_memory(data):
    minute, hourly = data
    ev = preview(CusumSampler(), bars={"1HOUR": hourly})
    lab = preview(TripleBarrierLabeler(), bars={"1HOUR": hourly, "1MIN": minute}, upstream={"events": ev})
    w = preview(UniquenessWeights(), bars={"1HOUR": hourly}, upstream={"labels": lab})
    f = preview(BaselineFeatures(), bars={"1HOUR": hourly})
    assert len(ev) > 50 and len(lab) == len(ev) == len(w)
    assert set(lab.frame["strategy_id"]) == {"cusum_h3_follow"}          # the sampler's label came along
    assert set(ev.frame["symbol"]) == {"PREVIEW"}
    assert all(c.ok for c in lab.checks) and {"name", "value"} <= set(f.frame.columns)
    assert "cusum" in ev._repr_html_() or "sampler/cusum@1" in ev._repr_html_()


def test_preview_equals_build(research, lake_source, bar_writer, data):
    minute, hourly = data
    bar_writer("EURJPY", hourly, interval="1HOUR")
    bar_writer("EURJPY", minute, interval="1MIN")
    ev_b = build(CusumSampler(), EURJPY, research=research, source=lake_source)
    lab_b = build(TripleBarrierLabeler(), EURJPY, research=research, source=lake_source,
                  upstream={"events": ev_b.artifact_key})
    ev_p = preview(CusumSampler(), source=lake_source, dataset=EURJPY)
    lab_p = preview(TripleBarrierLabeler(), source=lake_source, dataset=EURJPY, upstream={"events": ev_p})
    assert ev_p.frame.equals(read_artifact(research, Kind.SAMPLER, ev_b.artifact_key, EURJPY)[0])
    assert lab_p.frame.equals(read_artifact(research, Kind.LABELER, lab_b.artifact_key, EURJPY)[0])
    assert not (research.root / "preview").exists()


def test_years_and_plain_frames(data):
    minute, hourly = data
    ev = preview(CusumSampler(), bars={"1HOUR": hourly}, years=(2020,))
    assert set(ev.frame["t0"].dt.year()) == {2020}
    lab = preview(TripleBarrierLabeler(scan_interval=None), bars={"1HOUR": hourly},
                  upstream={"events": ev.frame})                     # a plain frame works too
    assert set(lab.frame["strategy_id"]) == {"events_follow"}


def test_preview_errors(data):
    minute, hourly = data
    with pytest.raises(ComponentError, match="not declared"):
        preview(CusumSampler(), bars={"1HOUR": hourly, "1MIN": minute})
    with pytest.raises(ComponentError, match="upstream"):
        preview(TripleBarrierLabeler(), bars={"1HOUR": hourly, "1MIN": minute})
    with pytest.raises(ComponentError, match="lack columns"):
        preview(CusumSampler(), bars={"1HOUR": hourly.drop("mid_close")})
    with pytest.raises(ComponentError, match="no data"):
        preview(CusumSampler())
