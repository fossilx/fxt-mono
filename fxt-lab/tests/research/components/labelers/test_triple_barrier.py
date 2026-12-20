from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from fxtlab.research.components.labelers import OUTCOME_CLASSES, TripleBarrierLabeler
from fxtlab.research.components.samplers import CusumSampler
from fxtlab.research.core import Kind, SymbolKey, build, components, plan_key, read_artifact, read_meta

EURJPY = SymbolKey(source="dukascopy", market="forex", symbol="EURJPY")
#: research_v1's TripleBarrierLabeler(...).label(...).with_side(...) on the same synthetic bars
#: (see tests/fxt/research/golden/make_golden.py)
GOLDEN = Path(__file__).parents[2] / "golden"
# v1's `ret` is the unsided touch return; v2 keeps it as `touch_ret` (`ret` is side-adjusted)
COMPARE = ["t0", "touch", "t1", "exit_price", "vol", "upper", "lower", "vertical_time", "side",
           "outcome", "meta_label", "touch_ret", "hours_to_exit"]


@pytest.fixture
def lake_m1(bar_writer, minute_hourly):
    minute, hourly = minute_hourly
    bar_writer("EURJPY", hourly, interval="1HOUR")
    bar_writer("EURJPY", minute, interval="1MIN")
    return minute, hourly


def build_chain(research, source, labeler: TripleBarrierLabeler, sampler: CusumSampler | None = None):
    ev = build(sampler or CusumSampler(), EURJPY, research=research, source=source)
    lab = build(labeler, EURJPY, research=research, source=source, upstream={"events": ev.artifact_key})
    df, _ = read_artifact(research, Kind.LABELER, lab.artifact_key, EURJPY)
    return ev, lab, df


# --- registration ----------------------------------------------------------------------------


def test_registered_with_v1_defaults():
    assert TripleBarrierLabeler.typeid() == "labeler/triple_barrier@1"
    cfg = TripleBarrierLabeler()
    assert (cfg.k, cfg.k_lower, cfg.vertical_bars, cfg.vol_span, cfg.vol_warmup, cfg.price) == (
        1.0, None, 48, 24, 24, "mid_close")                                      # v1's defaults
    entry = next(e for e in components.catalog("labeler") if e["name"] == "triple_barrier")
    assert entry["target_kind"] == "binary"
    assert [r["role"] for r in entry["requires"]] == ["events", "bars_1HOUR", "bars_1MIN"]


def test_validation():
    with pytest.raises(ValueError, match="unknown side rule"):
        TripleBarrierLabeler(side_rule="sideways")
    with pytest.raises(ValueError, match="coarser"):
        TripleBarrierLabeler(interval="1MIN", scan_interval="1HOUR")
    assert TripleBarrierLabeler(target="outcome").target_kind() == "multiclass"
    assert TripleBarrierLabeler(target="outcome").classes() == OUTCOME_CLASSES
    assert TripleBarrierLabeler(target="return").target_kind() == "regression"


# --- parity with v1 --------------------------------------------------------------------------


@pytest.mark.parametrize(("golden", "v2_params"), [
    ("default", {}),
    ("fade", {"side_rule": "fade"}),
    ("k05_n24", {"k": 0.5, "vertical_bars": 24}),
    ("klower2", {"k_lower": 2.0}),
    ("timeout_win", {"timeout_positive_is_win": True}),
    ("hourly_scan", {"scan_interval": None}),
])
def test_parity_with_v1(research, lake_source, lake_m1, golden, v2_params):
    _, _, v2 = build_chain(research, lake_source, TripleBarrierLabeler(**v2_params))
    v1 = pl.read_parquet(GOLDEN / f"tb_{golden}.parquet")
    assert v2.height == v1.height > 50
    assert set(v1["touch"]) >= {"upper", "lower", "vertical", "insufficient_data"}
    assert v2.select(COMPARE).equals(v1.select(COMPARE))


# --- contract --------------------------------------------------------------------------------


def test_labels_columns_strategy_and_statuses(research, lake_source, lake_m1):
    ev, lab, df = build_chain(research, lake_source, TripleBarrierLabeler())
    assert df.columns[:10] == ["event_id", "symbol", "strategy_id", "t0", "side", "t1", "ret",
                               "target", "status", "reason"]
    assert set(df["strategy_id"]) == {"cusum_h3_follow"}
    events, _ = read_artifact(research, Kind.SAMPLER, ev.artifact_key, EURJPY)
    assert df["event_id"].to_list() == events["event_id"].to_list()  # one label per event, same order

    bad = df.filter(pl.col("status") == "insufficient_data")
    assert bad.height > 0 and bad["target"].null_count() == bad.height
    assert set(bad["reason"]) <= {"no_vol", "end_of_data", "no_scan_bars"}
    assert "end_of_data" in set(bad["reason"])  # events in the last N bars of data
    ok = df.filter(pl.col("status") == "ok")
    assert ok["reason"].null_count() == ok.height
    assert (ok["ret"] == ok["side"].cast(pl.Float64) * ok["touch_ret"]).all()
    assert ok.filter(pl.col("outcome") == "pt")["ret"].min() > 0
    assert ok.filter(pl.col("outcome") == "sl")["ret"].max() < 0
    assert df.schema["target"] == pl.Int8

    meta = read_meta(research, lab.paths[0])
    assert set(meta.input_keys) == {"events", "bars_1HOUR", "bars_1MIN"}
    assert meta.input_keys["events"] == ev.artifact_key
    assert {r.root for r in meta.inputs} == {"lake", "research"}


@pytest.mark.parametrize(("target", "dtype"), [("outcome", pl.Int8), ("return", pl.Float64)])
def test_other_targets(research, lake_source, lake_m1, target, dtype):
    _, _, df = build_chain(research, lake_source, TripleBarrierLabeler(target=target))
    assert df.schema["target"] == dtype
    ok = df.filter(pl.col("status") == "ok")
    if target == "outcome":
        idx = {name: i for i, name in enumerate(OUTCOME_CLASSES)}
        assert ok["target"].to_list() == [idx[o] for o in ok["outcome"]]
    else:
        assert ok["target"].equals(ok["ret"], check_names=False)


def test_every_event_year_gets_a_file(research, lake_source, lake_m1):
    _, lab, _ = build_chain(research, lake_source, TripleBarrierLabeler())
    assert sorted(read_meta(research, p).year for p in lab.paths) == [2019, 2020]


# --- the touch cache -------------------------------------------------------------------------


def test_follow_and_fade_share_one_touch_scan(research, lake_source, lake_m1):
    ev, follow, f_df = build_chain(research, lake_source, TripleBarrierLabeler())
    assert follow.cache == (("touches", "miss"),)
    fade = build(TripleBarrierLabeler(side_rule="fade"), EURJPY, research=research, source=lake_source,
                 upstream={"events": ev.artifact_key})
    assert fade.cache == (("touches", "hit"),)
    assert fade.artifact_key != follow.artifact_key
    d_df, _ = read_artifact(research, Kind.LABELER, fade.artifact_key, EURJPY)
    assert set(d_df["strategy_id"]) == {"cusum_h3_fade"}
    assert d_df["touch"].equals(f_df["touch"]) and (d_df["side"] == -f_df["side"]).all()
    # lineage is the same with or without the cache: the 1MIN files are still listed
    f_meta, d_meta = read_meta(research, follow.paths[0]), read_meta(research, fade.paths[0])
    assert {r.path for r in d_meta.inputs} == {r.path for r in f_meta.inputs}
    # targets and timeout rules reuse it too; barrier settings don't
    t = build(TripleBarrierLabeler(target="outcome"), EURJPY, research=research, source=lake_source,
              upstream={"events": ev.artifact_key})
    assert t.cache == (("touches", "hit"),)
    k = build(TripleBarrierLabeler(k=0.5), EURJPY, research=research, source=lake_source,
              upstream={"events": ev.artifact_key})
    assert k.cache == (("touches", "miss"),)


def test_cache_is_per_event_set(research, lake_source, lake_m1):
    build_chain(research, lake_source, TripleBarrierLabeler())
    _, other, _ = build_chain(research, lake_source, TripleBarrierLabeler(), sampler=CusumSampler(h=2.0))
    assert other.cache == (("touches", "miss"),)


def test_changed_minute_bars_invalidate_the_cache(research, lake_source, lake_m1, bar_writer):
    minute, _ = lake_m1
    ev, first, _ = build_chain(research, lake_source, TripleBarrierLabeler())
    bar_writer("EURJPY", minute.with_columns(pl.col("mid_high") * 1.00001), interval="1MIN")
    again = build(TripleBarrierLabeler(), EURJPY, research=research, source=lake_source,
                  upstream={"events": ev.artifact_key})
    assert again.artifact_key == first.artifact_key   # format unchanged → same key
    assert again.status == "rebuilt" and again.cache == (("touches", "miss"),)
    fade = build(TripleBarrierLabeler(side_rule="fade"), EURJPY, research=research, source=lake_source,
                 upstream={"events": ev.artifact_key})
    assert fade.cache == (("touches", "hit"),)        # the rebuilt scan is reused


def test_labels_key_follows_the_events(research, lake_source, lake_m1):
    ev = build(CusumSampler(), EURJPY, research=research, source=lake_source)
    ev2 = build(CusumSampler(h=2.0), EURJPY, research=research, source=lake_source)
    k1 = plan_key(TripleBarrierLabeler(), lake_source, {"events": ev.artifact_key})
    k2 = plan_key(TripleBarrierLabeler(), lake_source, {"events": ev2.artifact_key})
    assert k1 != k2
    assert TripleBarrierLabeler().config_hash() == TripleBarrierLabeler().config_hash()
