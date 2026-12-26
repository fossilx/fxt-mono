from __future__ import annotations

import json
import shutil
from datetime import datetime

import polars as pl
import pytest
import toys
from toys import DS, ToyFlat, ToyHorizon, ToyJump, ToySamplerBase

from fxtlab.research.core import (
    ArtifactCollisionError,
    BuildError,
    ComponentError,
    ContractError,
    InputNotDeclared,
    Kind,
    MetaIntegrityError,
    build,
    component,
    components,
    plan_key,
    read_artifact,
    read_meta,
    stale_inputs,
)
from fxtlake.core.versioned import JSON_KEY, TYPE_KEY


def chain(research, source, h=1.0, n=2):
    ev = build(ToyJump(h=h), DS, research=research, source=source)
    lab = build(ToyHorizon(n=n), DS, research=research, source=source, upstream={"events": ev.artifact_key})
    w = build(ToyFlat(), DS, research=research, source=source, upstream={"labels": lab.artifact_key})
    return ev, lab, w


# --- keys -------------------------------------------------------------------------------------


def test_plan_key_matches_build_and_loads_nothing(research, source):
    planned = plan_key(ToyJump(), source)
    assert source.loads == 0
    res = build(ToyJump(), DS, research=research, source=source)
    assert res.artifact_key == planned and res.status == "built"


def test_upstream_change_changes_downstream_keys_not_configs(research, source):
    ev1, lab1, w1 = chain(research, source, h=1.0)
    ev2, lab2, w2 = chain(research, source, h=0.5)
    assert ev1.config_hash != ev2.config_hash
    assert lab1.config_hash == lab2.config_hash and w1.config_hash == w2.config_hash
    assert len({ev1.artifact_key, ev2.artifact_key}) == 2
    assert len({lab1.artifact_key, lab2.artifact_key}) == 2
    assert len({w1.artifact_key, w2.artifact_key}) == 2


def test_downstream_config_change_leaves_upstream_alone(research, source):
    ev1, lab1, _ = chain(research, source, n=2)
    ev2, lab2, _ = chain(research, source, n=3)
    assert ev1.artifact_key == ev2.artifact_key and ev2.status == "reused"
    assert lab1.artifact_key != lab2.artifact_key


def test_data_format_is_part_of_the_key(source):
    k1 = plan_key(ToyJump(), source)
    source.format_version = 2
    assert plan_key(ToyJump(), source) != k1


def test_upstream_roles_checked(research, source):
    with pytest.raises(BuildError, match="missing"):
        build(ToyHorizon(), DS, research=research, source=source)
    with pytest.raises(BuildError, match="unexpected"):
        build(ToyJump(), DS, research=research, source=source, upstream={"events": "0" * 12})
    with pytest.raises(BuildError, match="isn't built"):
        build(ToyHorizon(), DS, research=research, source=source, upstream={"events": "0" * 12})


def test_harness_kinds_arent_built(research, source):
    with components.scoped():
        from fxtlab.research.core import ComponentConfig

        @component("model", "toy_model", 1)
        class ToyModel(ComponentConfig):
            pass

        with pytest.raises(ComponentError, match="harness"):
            build(ToyModel(), DS, research=research, source=source)


# --- storage, metadata and lineage ------------------------------------------------------------


def test_layout_meta_and_lineage(research, source):
    ev, lab, w = chain(research, source)
    # year-partitioned, hive layout under key=
    rels = [research.relative(p) for p in ev.paths]
    assert rels == [
        f"sampler/key={ev.artifact_key}/source=test/market=forex/symbol=EURJPY/year=2020/EURJPY-2020.parquet",
        f"sampler/key={ev.artifact_key}/source=test/market=forex/symbol=EURJPY/year=2021/EURJPY-2021.parquet",
    ]
    # not partitioned by year → one file
    assert [p.name for p in w.paths] == ["EURJPY.parquet"]

    meta = read_meta(research, lab.paths[0])
    assert meta.input_keys == {"events": ev.artifact_key, "bars_1HOUR": "bars/1HOUR@TestBars1"}
    assert meta.config == {"n": 2} and meta.passed
    roots = {r.root for r in meta.inputs}
    assert roots == {"lake", "research"}  # bars + every events file read
    assert sum(r.root == "research" for r in meta.inputs) == 2
    assert meta.first_time.year == meta.year == 2020

    df, _ = read_artifact(research, Kind.SAMPLER, ev.artifact_key, DS)
    assert df.columns[:5] == ["event_id", "symbol", "t0", "direction", "price_t0"]
    assert "jump" in df.columns  # extras kept after the core columns
    assert df.height == ev.rows


def test_reuse_skips_the_implementation(research, source):
    build(ToyJump(), DS, research=research, source=source)
    assert toys.CALLS["sampler"] == 1
    again = build(ToyJump(), DS, research=research, source=source)
    assert again.status == "reused" and toys.CALLS["sampler"] == 1
    forced = build(ToyJump(), DS, research=research, source=source, rebuild="always")
    assert forced.status == "rebuilt" and toys.CALLS["sampler"] == 2


def test_empty_years_still_get_a_file(research, source):
    res = build(ToyJump(h=100.0), DS, research=research, source=source)  # never fires
    assert res.rows == 0
    assert sorted(read_meta(research, p).year for p in res.paths) == [2020, 2021]


# --- extending data (§4.3) ---------------------------------------------------------------------


def test_extending_data_keeps_the_key_and_rebuilds(research, source):
    ev1, lab1, _ = chain(research, source, n=12)
    before, _ = read_artifact(research, Kind.LABELER, lab1.artifact_key, DS)
    unresolved = set(before.filter(pl.col("ret").is_null())["event_id"])
    assert unresolved  # events in the last n hours of data can't be labeled yet
    # add more hours of 2021 (the old final file changes, a rebuild is needed)
    source.bars[("EURJPY", "1HOUR")] = toys.make_bars(datetime(2020, 12, 30), 72 + 48)

    stale = stale_inputs(read_meta(research, ev1.paths[-1]), source.sha256)
    assert [r.path for r in stale] == ["bars/EURJPY/1HOUR/2021.parquet"]

    ev2 = build(ToyJump(), DS, research=research, source=source)
    assert ev2.artifact_key == ev1.artifact_key
    assert ev2.status == "rebuilt" and ev2.rows > ev1.rows
    # downstream: events files changed, so labels are stale too, same key
    lab2 = build(ToyHorizon(n=12), DS, research=research, source=source,
                 upstream={"events": ev2.artifact_key})
    assert lab2.artifact_key == lab1.artifact_key and lab2.status == "rebuilt"
    # previously unresolvable labels at the old end of data now resolve
    after, _ = read_artifact(research, Kind.LABELER, lab1.artifact_key, DS)
    now = after.filter(pl.col("event_id").is_in(list(unresolved)))
    assert now.height == len(unresolved) and now["ret"].null_count() == 0


def test_rebuild_removes_years_no_longer_produced(research, source):
    ev = build(ToyJump(), DS, research=research, source=source)
    assert len(ev.paths) == 2
    source.bars[("EURJPY", "1HOUR")] = toys.make_bars(datetime(2021, 1, 1), 48)  # 2020 gone
    ev2 = build(ToyJump(), DS, research=research, source=source)
    assert [read_meta(research, p).year for p in ev2.paths] == [2021]
    assert len(research.files(Kind.SAMPLER, ev.artifact_key, DS)) == 1


# --- inputs ----------------------------------------------------------------------------------


def test_only_declared_inputs_are_visible(research, source):
    with components.scoped():
        @component("sampler", "toy_peek", 1)
        class Peek(ToySamplerBase):
            def requires(self):
                return ()

        @Peek.implementation
        def _peek(inputs, cfg):
            return inputs.bars("1HOUR")

        with pytest.raises(InputNotDeclared):
            build(Peek(), DS, research=research, source=source)


def test_only_opened_inputs_are_recorded(research, source):
    from fxtlab.research.core import Bars

    source.bars[("USDJPY", "1HOUR")] = toys.make_bars(datetime(2020, 12, 30), 72, seed=3)
    with components.scoped():
        @component("sampler", "toy_lazy", 1)
        class Lazy(ToySamplerBase):
            def requires(self):
                return (Bars("1HOUR", ("time", "close")), Bars("1HOUR", ("time", "close"), symbol="USDJPY"))

        @Lazy.implementation
        def _lazy(inputs, cfg):
            b = inputs.bars("1HOUR")  # never touches USDJPY
            return b.head(0).select(pl.col("time").alias("t0"), pl.lit(1, pl.Int8).alias("direction"),
                                    pl.col("close").alias("price_t0"))

        res = build(Lazy(), DS, research=research, source=source)
        meta = read_meta(research, res.paths[0])
        assert "bars_1HOUR_USDJPY" in meta.input_keys  # declared → part of the key
        assert all("USDJPY" not in r.path for r in meta.inputs)  # not opened → not in inputs


# --- contracts -------------------------------------------------------------------------------


def _bad_sampler(name, fn):
    @component("sampler", name, 1)
    class Bad(ToySamplerBase):
        def requires(self):
            return ToyJump().requires()

    Bad.implementation(fn)
    return Bad


@pytest.mark.parametrize(
    ("name", "fn", "match"),
    [
        ("bad_builder_col", lambda i, c: pl.DataFrame({"symbol": ["x"]}), "builder-owned"),
        ("bad_missing", lambda i, c: pl.DataFrame({"t0": [datetime(2021, 1, 1)]}), "missing"),
        ("bad_dtype", lambda i, c: pl.DataFrame({"t0": [datetime(2021, 1, 1)], "direction": [1],
                                                 "price_t0": [1.0]}), "dtypes"),
        ("bad_dup", lambda i, c: pl.DataFrame({"t0": [datetime(2021, 1, 1)] * 2,
                                               "direction": pl.Series([1, 1], dtype=pl.Int8),
                                               "price_t0": [1.0, 1.0]}), "key_unique"),
        ("bad_check", lambda i, c: pl.DataFrame({"t0": [datetime(2021, 1, 1)],
                                                 "direction": pl.Series([2], dtype=pl.Int8),
                                                 "price_t0": [1.0]}), "direction_pm1"),
        ("bad_type", lambda i, c: {"t0": []}, "not a polars DataFrame"),
    ],
)
def test_contract_failures_write_nothing(research, source, name, fn, match):
    with components.scoped():
        Bad = _bad_sampler(name, fn)
        with pytest.raises((ContractError, ComponentError), match=match):
            build(Bad(), DS, research=research, source=source)
        assert not research.root.exists() or not list(research.root.rglob("*.parquet"))


# --- integrity -------------------------------------------------------------------------------


def test_tampered_meta_is_rejected(research, source):
    ev = build(ToyJump(), DS, research=research, source=source)
    path = ev.paths[0]
    store = research.parquet_store()
    df, kv = store.read(path)
    md = json.loads(kv[JSON_KEY])
    md["config"]["h"] = 9.0  # claim different settings under the same hashes
    store.write(df, path, metadata={TYPE_KEY: kv[TYPE_KEY], JSON_KEY: json.dumps(md)})
    with pytest.raises(MetaIntegrityError):
        read_meta(research, path)


def test_foreign_file_under_a_key_is_a_collision(research, source):
    a = build(ToyJump(h=1.0), DS, research=research, source=source)
    b_key = plan_key(ToyJump(h=0.5), source)
    target = research.file_path(Kind.SAMPLER, b_key, DS, 2020)
    target.parent.mkdir(parents=True)
    shutil.copy(a.paths[0], target)  # a file claiming key a, sitting in b's folder
    with pytest.raises(ArtifactCollisionError):
        build(ToyJump(h=0.5), DS, research=research, source=source)
