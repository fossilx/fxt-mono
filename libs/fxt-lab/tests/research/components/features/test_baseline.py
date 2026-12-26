from __future__ import annotations

import math
import statistics
from datetime import UTC, datetime, timedelta

import polars as pl
import pytest

from fxtlab.research.components.features import (
    BaselineFeatures,
    FeatureGroupConfig,
    FeatureSpec,
    features_at,
    load_features,
    to_wide,
)
from fxtlab.research.components.samplers import CusumSampler
from fxtlab.research.core import (
    ComponentError,
    Kind,
    SymbolKey,
    build,
    component,
    components,
    read_artifact,
    read_meta,
)

EURJPY = SymbolKey(source="dukascopy", market="forex", symbol="EURJPY")


def with_market_columns(bars: pl.DataFrame) -> pl.DataFrame:
    n = bars.height
    return bars.with_columns(
        pl.Series("spread_mean", [0.008 + 0.002 * math.sin(i / 7) for i in range(n)]),
        pl.Series("tick_count", [200 + (i * 37) % 150 for i in range(n)], dtype=pl.UInt32),
    )


@pytest.fixture
def hourly(bar_maker):
    return with_market_columns(bar_maker(datetime(2019, 11, 18, tzinfo=UTC), 1500))


@pytest.fixture
def built(research, lake_source, bar_writer, hourly):
    bar_writer("EURJPY", hourly)
    res = build(BaselineFeatures(), EURJPY, research=research, source=lake_source)
    return res, load_features(research, res.artifact_key, EURJPY)


def wide_of(long: pl.DataFrame, cfg: BaselineFeatures | None = None) -> pl.DataFrame:
    return to_wide(long, (cfg or BaselineFeatures()).specs())


# --- declaration -----------------------------------------------------------------------------


def test_registered_and_described():
    cfg = BaselineFeatures()
    assert cfg.typeid() == "feature_group/baseline@1" and cfg.join == "bar"
    assert len(cfg.names()) == 16
    assert cfg.signed_names() == ("ret_1b", "ret_1b_z", "ret_4b", "ret_4b_z", "ret_24b", "ret_24b_z",
                                  "ret_120b", "ret_120b_z")
    entry = next(e for e in components.catalog("feature_group") if e["name"] == "baseline")
    assert entry["join"] == "bar" and len(entry["specs"]) == 16
    assert entry["requires"][0]["columns"] == ("time", "mid_close", "spread_mean", "tick_count")
    assert "vol_ratio_10b_50b" in BaselineFeatures(short=10, long=50).names()  # names carry parameters


def test_validation():
    with pytest.raises(ValueError, match="short must be smaller"):
        BaselineFeatures(short=120, long=24)
    with pytest.raises(ValueError, match="ret_horizons"):
        BaselineFeatures(ret_horizons=(4, 1))
    with pytest.raises(ValueError, match="levels"):
        FeatureSpec(name="regime", dtype="category")
    with pytest.raises(ValueError, match="numeric"):
        FeatureSpec(name="flag", dtype="bool", signed=True)
    with pytest.raises(ValueError, match="lowercase"):
        FeatureSpec(name="Ret")


# --- the stored table ------------------------------------------------------------------------


def test_long_table(research, built, hourly):
    res, long = built
    assert long.columns == ["symbol", "bar_time", "name", "value", "value_str"]
    assert set(long["name"]) == set(BaselineFeatures().names())
    assert long["value"].null_count() == 0 and long["value"].is_finite().all()
    assert long["value_str"].null_count() == long.height
    assert long.select("bar_time", "name").is_unique().all()
    assert sorted(read_meta(research, p).year for p in res.paths) == [2019, 2020]
    # bar_time is the close: open + 1h
    first_close = hourly["time"].min() + timedelta(hours=1)
    assert long["bar_time"].min() == first_close


def test_warmup_is_absent(built, hourly):
    _, long = built
    wide = wide_of(long)
    closes = (hourly["time"] + timedelta(hours=1)).to_list()
    first = {n: wide.filter(pl.col(n).is_not_null())["bar_time"].min() for n in ("ret_1b", "ret_120b")}
    assert first["ret_1b"] == closes[1]
    assert first["ret_120b"] == closes[120]
    assert wide["hour_utc"].null_count() == 0 and wide["dow_utc"].null_count() == 0


def test_values_match_a_plain_reference(built, hourly):
    _, long = built
    wide = wide_of(long)
    cfg = BaselineFeatures()
    times = hourly["time"].to_list()
    px = hourly["mid_close"].to_list()
    spread = hourly["spread_mean"].to_list()
    ticks = [float(x) for x in hourly["tick_count"].to_list()]
    r1 = [None] + [math.log(px[i] / px[i - 1]) for i in range(1, len(px))]
    r1_vol = [None] + [None if (times[i] - times[i - 1]) > timedelta(hours=3) else r1[i]
                       for i in range(1, len(px))]

    def vol(i, w):
        win = [x for x in r1_vol[i - w + 1:i + 1] if x is not None] if i - w + 1 >= 0 else None
        return statistics.stdev(win) if win is not None and len(win) >= math.ceil(0.9 * w) else None

    for i in (130, 400, 777, 1499):
        row = wide.filter(pl.col("bar_time") == times[i] + timedelta(hours=1)).row(0, named=True)
        assert row["ret_24b"] == pytest.approx(math.log(px[i] / px[i - 24]), rel=1e-12)
        assert row["vol_24b"] == pytest.approx(vol(i, 24), rel=1e-9)
        assert row["vol_120b"] == pytest.approx(vol(i, 120), rel=1e-9)
        assert row["ret_4b_z"] == pytest.approx(math.log(px[i] / px[i - 4]) / (vol(i, 120) * 2), rel=1e-9)
        sp24 = statistics.fmean(spread[k] / px[k] for k in range(i - 23, i + 1)) * 1e4
        assert row["spread_bp_24b"] == pytest.approx(sp24, rel=1e-9)
        tr = statistics.fmean(ticks[i - 23:i + 1]) / statistics.fmean(ticks[i - 119:i + 1])
        assert row["tick_ratio_24b_120b"] == pytest.approx(tr, rel=1e-9)
        close = times[i] + timedelta(hours=1)
        assert (row["hour_utc"], row["dow_utc"]) == (close.hour, close.isoweekday())
    assert cfg.min_samples(24) == 22


def test_weekend_returns_kept_but_left_out_of_vol(built, hourly):
    _, long = built
    wide = wide_of(long)
    times = hourly["time"].to_list()
    i = next(k for k in range(1, len(times)) if times[k] - times[k - 1] > timedelta(hours=3))
    row = wide.filter(pl.col("bar_time") == times[i] + timedelta(hours=1)).row(0, named=True)
    px = hourly["mid_close"].to_list()
    assert row["ret_1b"] == pytest.approx(math.log(px[i] / px[i - 1]))   # a weekend is one bar


def test_point_in_time(research, lake_source, bar_writer, hourly):
    cut = hourly["time"][900]
    bar_writer("EURJPY", hourly.filter(pl.col("time") < cut))
    short = wide_of(load_features(research, build(BaselineFeatures(), EURJPY, research=research,
                                                  source=lake_source).artifact_key, EURJPY))
    altered = pl.concat([hourly.filter(pl.col("time") < cut),
                         hourly.filter(pl.col("time") >= cut).with_columns(pl.col("mid_close") * 1.05,
                                                                           pl.col("spread_mean") * 3)])
    bar_writer("EURJPY", altered)
    res = build(BaselineFeatures(), EURJPY, research=research, source=lake_source)
    assert res.status == "rebuilt"
    long = wide_of(load_features(research, res.artifact_key, EURJPY))
    assert long.filter(pl.col("bar_time") <= cut).equals(short)


# --- joining to events ------------------------------------------------------------------------


def test_features_at_events(research, lake_source, built):
    res, long = built
    ev = build(CusumSampler(), EURJPY, research=research, source=lake_source)
    events, _ = read_artifact(research, Kind.SAMPLER, ev.artifact_key, EURJPY)
    X = features_at(events, wide_of(long))
    assert X.height == events.height and X["event_id"].equals(events["event_id"])
    assert (X["feature_time"] == X["t0"]).all()                     # same bars: exact match
    assert X.schema["hour_utc"] == pl.Int64 and X.schema["ret_24b"] == pl.Float64
    late = X.filter(pl.col("t0") > pl.col("t0").min() + timedelta(days=10))
    assert late["vol_120b"].null_count() == 0


def test_features_at_is_backward_with_tolerance():
    wide = pl.DataFrame({"symbol": ["A", "A", "B"],
                         "bar_time": [datetime(2020, 1, 1, h, tzinfo=UTC) for h in (1, 3, 1)],
                         "f": [1.0, 3.0, 9.0]})
    rows = pl.DataFrame({"symbol": ["A", "A", "A", "B", "A"],
                         "t0": [datetime(2020, 1, 1, h, m, tzinfo=UTC)
                                for h, m in ((3, 0), (1, 30), (0, 30), (1, 0), (5, 0))]})
    out = features_at(rows, wide)
    assert out["f"].to_list() == [3.0, 1.0, None, 9.0, None]   # never later; 5:00 is past tolerance
    assert features_at(rows, wide, tolerance=timedelta(hours=3))["f"].to_list()[-1] == 3.0
    with pytest.raises(ValueError, match="clash"):
        features_at(rows.with_columns(pl.lit(1.0).alias("f")), wide)


# --- group contract ---------------------------------------------------------------------------


class _Toy(FeatureGroupConfig):
    def specs(self):
        return (FeatureSpec(name="session", dtype="category", levels=("asia", "europe", "us")),
                FeatureSpec(name="up", dtype="bool"))


def test_category_and_bool_features(research, lake_source, bar_writer, hourly):
    bar_writer("EURJPY", hourly)
    with components.scoped():
        Toy = component("feature_group", "toy_session", 1)(type("ToySession", (_Toy,), {}))

        @Toy.implementation
        def _session(inputs, cfg):
            b = cfg.bars(inputs)
            h = pl.col("bar_time").dt.hour()
            return b.select("bar_time",
                            pl.when(h < 8).then(pl.lit("asia")).when(h < 14).then(pl.lit("europe"))
                            .otherwise(pl.lit("us")).alias("session"),
                            (pl.col("mid_close").diff() > 0).alias("up"))

        res = build(Toy(), EURJPY, research=research, source=lake_source)
        long = load_features(research, res.artifact_key, EURJPY)
        assert long.filter(pl.col("name") == "session")["value"].null_count() == hourly.height
        wide = to_wide(long, Toy().specs())
        assert wide.schema["session"] == pl.Enum(["asia", "europe", "us"])
        assert wide.schema["up"] == pl.Boolean
        assert wide["up"].null_count() == 1                       # first bar has no diff → absent


def test_wrong_columns_are_rejected(research, lake_source, bar_writer, hourly):
    bar_writer("EURJPY", hourly)
    with components.scoped():
        Bad = component("feature_group", "toy_bad", 1)(type("ToyBad", (_Toy,), {}))
        Bad.implementation(lambda inputs, cfg: cfg.bars(inputs).select("bar_time", pl.lit(1.0).alias("x")))
        with pytest.raises(ComponentError, match="missing"):
            build(Bad(), EURJPY, research=research, source=lake_source)
