""" fxtlab.manager.sources: Donchian breakout and the random control. """
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.manager.market import MarketData, atr_table
from fxtlab.manager.sources import (
    DonchianConfig, RandomEntryConfig, build_proposals, donchian_proposals, random_proposals,
)
from fxtlab.manager.sources.random_entry import matched_rate
from fxtlab.manager.testing import random_walk_minutes

T0 = datetime(2024, 1, 8, tzinfo=UTC)


def _hours(closes: list[float], rng: float = 0.10) -> pl.DataFrame:
    n = len(closes)
    c = np.asarray(closes, dtype=float)
    return pl.DataFrame({
        "time": [T0 + timedelta(hours=i) for i in range(n)],
        "mid_open": c, "mid_high": c + rng / 2, "mid_low": c - rng / 2, "mid_close": c,
        "bid_close": c - 0.01, "ask_close": c + 0.01, "spread_mean": 0.02,
    }).with_columns(pl.col("time").cast(pl.Datetime("us", "UTC")))


def test_breakout_fires_once_per_run():
    closes = [150.0] * 30 + [150.10, 150.20, 150.30] + [150.30] * 5
    p = donchian_proposals(_hours(closes), DonchianConfig(), "EURJPY")
    assert p.height == 1
    row = p.row(0, named=True)
    assert row["side"] == 1 and row["time"] == T0 + timedelta(hours=31)      # close of bar 30
    atr = atr_table(_hours(closes), 20).filter(pl.col("close_time") == row["time"])["atr"][0]
    assert row["stop_loss"] == pytest.approx(150.10 - 2.0 * atr)
    assert row["source_id"] == "donchian_20_follow" and row["take_profit"] is None
    # every bar beyond the channel when first_only is off
    assert donchian_proposals(_hours(closes), DonchianConfig(first_only=False), "EURJPY").height == 3


def test_short_and_fade():
    closes = [150.0] * 30 + [149.90]
    p = donchian_proposals(_hours(closes), DonchianConfig(), "EURJPY")
    assert p["side"].to_list() == [-1] and p["stop_loss"][0] > 149.90
    f = donchian_proposals(_hours(closes), DonchianConfig(side_rule="fade"), "EURJPY")
    assert f["side"].to_list() == [1] and f["stop_loss"][0] < 149.90
    assert f["proposal_id"][0] != p["proposal_id"][0]


def test_point_in_time():
    md = MarketData.from_frames("EURJPY", random_walk_minutes(2021, 2021, seed=2))
    h = md.hours
    cut = h["time"][h.height // 2]
    full = donchian_proposals(h, DonchianConfig(), "EURJPY")
    changed = h.with_columns(
        pl.when(pl.col("time") > cut).then(pl.col(c) * 1.01).otherwise(pl.col(c)).alias(c)
        for c in ("mid_open", "mid_high", "mid_low", "mid_close"))
    part = donchian_proposals(changed, DonchianConfig(), "EURJPY")
    # proposals stamped at or before `cut` + 1h only used bars up to cut
    lim = cut + timedelta(hours=1)
    assert full.filter(pl.col("time") <= lim).equals(part.filter(pl.col("time") <= lim))


def test_random_source():
    md = MarketData.from_frames("EURJPY", random_walk_minutes(2021, 2021, seed=2))
    real = donchian_proposals(md.hours, DonchianConfig(), "EURJPY")
    rate = matched_rate(real, md.hours)
    cfg = RandomEntryConfig(rate=rate, seed=3)
    a = random_proposals(md.hours, cfg, "EURJPY")
    assert a.equals(build_proposals(md.hours, cfg, "EURJPY"))
    assert abs(a.height - real.height) < 5 * np.sqrt(real.height)
    assert 0.4 < (a["side"] == 1).mean() < 0.6
    # a bar's draw doesn't depend on the other bars
    b = random_proposals(md.hours.filter(pl.col("time").dt.month() >= 6), cfg, "EURJPY")
    late = a.filter(pl.col("time").dt.month() >= 7)
    assert late.equals(b.filter(pl.col("time").dt.month() >= 7))
    assert not a.equals(random_proposals(md.hours, RandomEntryConfig(rate=rate, seed=4), "EURJPY"))


#!-- classic sources
def test_ma_cross_fires_once_per_cross():
    from fxtlab.manager.sources import MACrossConfig, ma_cross_proposals
    # a gentle decline (fast below slow), a rise (cross up), a fall (cross down)
    closes = list(101 - 0.02 * np.arange(60)) + list(99.8 + 0.08 * np.arange(1, 41)) + list(103 - 0.08 * np.arange(1, 81))
    p = ma_cross_proposals(_hours(closes), MACrossConfig(fast=5, slow=20), "EURJPY")
    assert p["side"].to_list() == [1, -1]
    assert T0 + timedelta(hours=60) < p["time"][0] < T0 + timedelta(hours=100) < p["time"][1]
    with pytest.raises(ValueError):
        MACrossConfig(fast=50, slow=20)


def test_rsi_revert_fires_when_leaving_an_extreme():
    from fxtlab.manager.sources import RSIRevertConfig, rsi_revert_proposals
    closes = list(100 - 0.1 * np.arange(30)) + list(97.1 + 0.1 * np.arange(1, 60)) + list(103 - 0.1 * np.arange(1, 30))
    p = rsi_revert_proposals(_hours(closes), RSIRevertConfig(n=14), "EURJPY")
    assert p["side"].to_list() == [1, -1]                       # out of oversold, then out of overbought
    f = rsi_revert_proposals(_hours(closes), RSIRevertConfig(n=14, side_rule="fade"), "EURJPY")
    assert f["side"].to_list() == [-1, 1]
    assert RSIRevertConfig().label == "rsi_14_30_70_follow"


def test_bar_source_union_and_registry():
    from pydantic import TypeAdapter

    from fxtlab.manager.sources import BAR_SOURCES, BarSource, MACrossConfig, RSIRevertConfig
    ta = TypeAdapter(BarSource)
    assert isinstance(ta.validate_python({"kind": "ma_cross"}), MACrossConfig)
    assert isinstance(ta.validate_python({"kind": "rsi_revert", "interval": "4HOUR"}), RSIRevertConfig)
    assert set(BAR_SOURCES) == {"donchian", "ma_cross", "rsi_revert"}
    assert len({c().hash for c in BAR_SOURCES.values()}) == 3
