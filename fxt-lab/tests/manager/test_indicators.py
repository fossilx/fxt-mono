""" fxtlab.manager.indicators + context features: bar boundaries, no look-ahead, zone geometry. """
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.manager.broker import BrokerConfig
from fxtlab.manager.features import CONTEXT_FEATURES, context_features
from fxtlab.manager.indicators import _zones, pivots, resample, sr_at, trend_table
from fxtlab.manager.market import MarketData
from fxtlab.manager.sources import DonchianConfig, donchian_proposals
from fxtlab.manager.testing import random_walk_minutes


def _hours(closes, t0=datetime(2024, 1, 8, tzinfo=UTC), rng=0.1) -> pl.DataFrame:
    c = np.asarray(closes, dtype=float)
    return pl.DataFrame({"time": [t0 + timedelta(hours=i) for i in range(len(c))], "mid_open": c,
                         "mid_high": c + rng / 2, "mid_low": c - rng / 2, "mid_close": c}).with_columns(
        pl.col("time").cast(pl.Datetime("us", "UTC")))


@pytest.fixture(scope="module")
def md() -> MarketData:
    return MarketData.from_frames("EURJPY", random_walk_minutes(2020, 2021, seed=5))


def test_resample_boundaries(md):
    b4 = resample(md.hours, 4)
    assert set(b4["time"].dt.hour().unique().to_list()) <= {2, 6, 10, 14, 18, 22}
    assert (b4["close_time"] - b4["time"] == timedelta(hours=4)).all()
    bd = resample(md.hours, 24)
    assert set(bd["time"].dt.hour().unique().to_list()) == {22}
    assert (bd["n_hours"] >= 6).all()                       # Sunday stubs and holidays dropped
    one = resample(md.hours, 1)
    assert one.height == md.hours.height
    with pytest.raises(ValueError):
        resample(md.hours, 3)


def test_trend_state():
    up = trend_table(resample(_hours(np.linspace(100, 110, 200)), 1))
    assert (up["trend"] == 1).all() and (up["ma_dist"] > 0).all()
    down = trend_table(resample(_hours(np.linspace(110, 100, 200)), 1))
    assert (down["trend"] == -1).all()


def test_pivots_are_confirmed_k_bars_later_and_never_look_ahead():
    c = np.r_[np.full(10, 100.0), 101.0, np.full(10, 100.0)]          # one swing high at bar 10
    b = resample(_hours(c), 1)
    pv = pivots(b, k=3, atr_n=2)
    hi = pv.filter(pl.col("kind") == "high")
    assert hi.height == 1 and hi["level"][0] == pytest.approx(101.05)
    assert hi["confirmed"][0] - hi["bar_close"][0] == timedelta(hours=3)
    # changing bars after a pivot's confirmation never changes it
    md_ = MarketData.from_frames("EURJPY", random_walk_minutes(2021, 2021, seed=2))
    b4 = resample(md_.hours, 4)
    cut = b4["close_time"][b4.height // 2]
    later = b4.with_columns(pl.when(pl.col("close_time") > cut).then(pl.col(c) * 1.03).otherwise(pl.col(c)).alias(c)
                            for c in ("mid_open", "mid_high", "mid_low", "mid_close"))
    a = pivots(b4).filter(pl.col("confirmed") <= cut)
    assert a.equals(pivots(later).filter(pl.col("confirmed") <= cut))


def test_zones_and_sr_geometry():
    centers, counts = _zones(np.array([1.0, 1.02, 1.04, 1.30, 1.31, 2.0]), 0.05)
    assert counts.tolist() == [3, 2, 1] and centers[0] == pytest.approx(1.02)
    # chained levels 0.04 apart can't become one wide zone
    _c, n = _zones(np.arange(0, 1.0, 0.04), 0.05)
    assert n.max() <= 2
    t = datetime(2024, 3, 1, tzinfo=UTC)
    pv = pl.DataFrame({"bar_close": [t - timedelta(hours=10)] * 3, "confirmed": [t - timedelta(hours=5)] * 3,
                       "level": [101.0, 101.02, 99.0], "kind": ["high", "high", "low"], "atr": [0.5] * 3})
    atr = pl.DataFrame({"close_time": [t - timedelta(hours=1)], "atr": [0.5]})
    out = sr_at(pv, atr, pl.Series([t]), np.array([100.0]), lookback_hours=48)
    assert out["above_atr"][0] == pytest.approx(1.01 / 0.5) and out["above_strength"][0] == 2
    assert out["below_atr"][0] == pytest.approx(2.0) and out["below_strength"][0] == 1
    # a swing not yet confirmed at t is invisible
    late = pv.with_columns(pl.lit(t + timedelta(hours=1)).alias("confirmed"))
    o2 = sr_at(late, atr, pl.Series([t]), np.array([100.0]), lookback_hours=48, cap_atr=10)
    assert o2["above_atr"][0] == 10 and o2["above_strength"][0] == 0


def test_context_features_point_in_time_and_alignment(md):
    p = donchian_proposals(md.hours, DonchianConfig(), "EURJPY")
    x = context_features(md.hours, p)
    assert x.columns == ["proposal_id", *CONTEXT_FEATURES] and x.height > 0.8 * p.height
    flip = context_features(md.hours, p.with_columns(-pl.col("side"))).sort("proposal_id")
    xs = x.sort("proposal_id")
    assert np.allclose(flip["trend_1d"].to_numpy(), -xs["trend_1d"].to_numpy())
    assert np.allclose(flip["room_atr"].to_numpy(), xs["back_atr"].to_numpy())
    cut = md.hours["time"][md.hours.height // 2]
    later = md.hours.with_columns(pl.when(pl.col("time") > cut).then(pl.col(c) * 1.02).otherwise(pl.col(c)).alias(c)
                                  for c in ("mid_open", "mid_high", "mid_low", "mid_close"))
    early = p.filter(pl.col("time") <= cut + timedelta(hours=1))
    assert context_features(md.hours, early).equals(context_features(later, early))


def test_donchian_4h_and_trend_filter(md):
    p4 = donchian_proposals(md.hours, DonchianConfig(interval="4HOUR"), "EURJPY")
    assert set(p4["time"].dt.hour().unique().to_list()) <= {2, 6, 10, 14, 18, 22}
    p1 = donchian_proposals(md.hours, DonchianConfig(), "EURJPY")
    assert p4.height < p1.height / 2
    w = donchian_proposals(md.hours, DonchianConfig(trend_filter="with"), "EURJPY")
    a = donchian_proposals(md.hours, DonchianConfig(trend_filter="against"), "EURJPY")
    key = ["time", "side"]
    assert w.join(a, on=key, how="inner").height == 0
    assert w.height + a.height < p1.height
    assert set(w.select(key).rows()) <= set(p1.select(key).rows())
    assert DonchianConfig(interval="4HOUR").label == "donchian_20_4h_follow"
    assert DonchianConfig(trend_filter="with").label == "donchian_20_follow_with1day"
    t = int(md.t[len(md) // 2])
    assert md.atr_at(t, 20, 4) > md.atr_at(t, 20, 1)
    assert BrokerConfig(atr_hours=4).hash != BrokerConfig().hash
