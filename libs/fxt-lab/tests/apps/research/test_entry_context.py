""" trade_manager/p03_entry_context: planted effects are found, a random walk shows nothing. """
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.manager.features import CONTEXT_FEATURES, ENTRY_FEATURES
from fxtlab.apps.research.trade_manager.p01_rule_baselines.config import BaselineConfig
from fxtlab.apps.research.trade_manager.p01_rule_baselines.study import run_study
from fxtlab.apps.research.trade_manager.p03_entry_context.config import HYPOTHESES, EntryContextConfig
from fxtlab.apps.research.trade_manager.p03_entry_context.study import (
    ContextResults, Dataset, build_dataset, buckets, compare_groups, run_context,
)


def _planted(seed: int = 0, n_per_year: int = 300) -> Dataset:
    rng = np.random.default_rng(seed)
    rows = []
    for y in range(2013, 2021):
        t0 = datetime(y, 1, 10, tzinfo=UTC)
        for i in range(n_per_year):
            f = {c: rng.normal() for c in (*ENTRY_FEATURES, *CONTEXT_FEATURES)}
            f["trend_1d"] = float(rng.choice([-1, 0, 1]))
            f["back_strength"] = float(rng.integers(0, 4))
            r = 0.3 * f["trend_1d"] + rng.normal(0, 0.5)
            rows.append({"proposal_id": f"{y}-{i}", "kind": "real", "symbol": "EURJPY",
                         "time": t0 + timedelta(hours=12 * i), "year": y, "end_time": t0 + timedelta(hours=12 * i + 6),
                         **f, "r": r})
    df = pl.DataFrame(rows).with_columns(pl.col("time", "end_time").dt.cast_time_unit("us"))
    return Dataset(df.select("proposal_id", "kind", "symbol", "time", "year", "end_time", *ENTRY_FEATURES,
                             *CONTEXT_FEATURES, "r"))


def test_planted_trend_effect():
    ds = _planted()
    res = run_context(ds, EntryContextConfig(baseline="planted", kinds=("real",), model="ridge"))
    h = {r["key"]: r for r in res.hypotheses.iter_rows(named=True)}
    assert h["H1"]["diff"] == pytest.approx(0.6, abs=0.1) and h["H1"]["t"] > 5
    assert abs(h["H5"]["t"]) < 3
    f = {r["feature_set"]: r for r in res.filter_summary().iter_rows(named=True)}
    assert f["entry+context"]["t_gap"] > 5 and f["entry+context"]["gap"] > f["entry"]["gap"] + 0.2
    assert any("H1 daily trend" in c and "supported" in c for c in res.conclusions())


def test_buckets_and_groups():
    d = _planted().rows
    b = buckets(d, "trend_1d")
    assert b["bucket"].to_list() == ["-1.0", "0.0", "1.0"] and b["net_r"].is_sorted()
    q = buckets(d, "room_atr")
    assert q.height == 5 and q["n"].sum() == d.height
    g = compare_groups(d.head(40), HYPOTHESES[0])
    assert g["t"] is None                                    # too few per group


@pytest.fixture(scope="module")
def walk() -> ContextResults:
    cfg = BaselineConfig(data="synthetic", synthetic_years=(2017, 2021), random_seeds=1,
                         policies=({"kind": "breakeven_trail"},))
    base = run_study(None, cfg)
    c = EntryContextConfig(baseline=cfg.hash, model="ridge")
    return run_context(build_dataset(base, None, c), c)


def test_random_walk_shows_nothing(walk, tmp_path):
    h = walk.hypotheses.drop_nulls("t")
    assert h.height >= 8 and (h["t"].abs() < 3).all()
    s = walk.filter_summary().drop_nulls("t_gap")
    assert (s["t_gap"] < 3).all()
    back = ContextResults.load(walk.save(tmp_path))
    assert back.cfg == walk.cfg and back.hypotheses.equals(walk.hypotheses)


def test_trend_filtered_study_has_matching_control():
    from fxtlab.manager.sources import DonchianConfig
    cfg = BaselineConfig(data="synthetic", synthetic_years=(2020, 2021), random_seeds=2,
                         source=DonchianConfig(trend_filter="with"), policies=({"kind": "breakeven_trail"},))
    r = run_study(None, cfg)
    n = r.proposals.group_by("kind").len().sort("kind")["len"].to_list()     # random (2 seeds), real
    assert abs(n[0] / 2 - n[1]) < 4 * np.sqrt(n[1])


def test_no_drift_warning_on_a_trending_walk():
    """ Random longs make money on a trending walk; that's drift, not a simulator leak. """
    from fxtlab.manager.market import MarketData
    from fxtlab.manager.testing import random_walk_minutes
    from fxtlab.apps.research.trade_manager.p01_rule_baselines.study import study_from_market
    md = MarketData.from_frames("EURJPY", random_walk_minutes(2019, 2021, seed=3, drift=0.0004))
    cfg = BaselineConfig(random_seeds=2, policies=({"kind": "trail_only", "trail": "wide"},))
    res = study_from_market({"EURJPY": md}, cfg)
    rnd = res.episodes.filter((pl.col("kind") == "random") & pl.col("accepted"))
    longs = rnd.filter(pl.col("side") == 1)["net_r"].mean()
    shorts = rnd.filter(pl.col("side") == -1)["net_r"].mean()
    assert longs > 0 > shorts
    c = res.conclusions()
    assert not any("WARNING" in x for x in c)
    assert any(x.startswith("random proposals under") and "longs +" in x for x in c)
