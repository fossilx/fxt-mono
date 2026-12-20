""" trade_manager/p02_policy_bandit: a planted signal is found, a random walk shows nothing. """
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.manager.features import ENTRY_FEATURES, SIGNED, bar_features, entry_features
from fxtlab.manager.market import MarketData
from fxtlab.manager.sources import DonchianConfig, donchian_proposals
from fxtlab.manager.testing import random_walk_minutes
from fxtlab.apps.research.trade_manager.p01_rule_baselines.config import BaselineConfig
from fxtlab.apps.research.trade_manager.p01_rule_baselines.study import run_study
from fxtlab.apps.research.trade_manager.p02_policy_bandit.config import BanditConfig
from fxtlab.apps.research.trade_manager.p02_policy_bandit.study import (
    DECLINE, BanditResults, Dataset, build_dataset, run_bandit,
)


#!-- features
def test_features_point_in_time_and_alignment():
    md = MarketData.from_frames("EURJPY", random_walk_minutes(2021, 2021, seed=4))
    h = md.hours
    cut = h["time"][h.height // 2]
    full = bar_features(h)
    later = h.with_columns(pl.when(pl.col("time") > cut).then(pl.col(c) * 1.02).otherwise(pl.col(c)).alias(c)
                           for c in ("mid_open", "mid_high", "mid_low", "mid_close"))
    lim = cut + timedelta(hours=1)
    assert full.filter(pl.col("close_time") <= lim).equals(bar_features(later).filter(pl.col("close_time") <= lim))
    p = donchian_proposals(h, DonchianConfig(), "EURJPY")
    x = entry_features(h, p)
    assert x.columns == ["proposal_id", *ENTRY_FEATURES] and x.height > 0.9 * p.height
    # breakouts in the trade's direction: aligned range position sits near the top
    assert x["range_pos_24"].mean() > 0.3
    flipped = entry_features(h, p.with_columns(-pl.col("side")))
    assert np.allclose(flipped["ret_24_z"].to_numpy(), -x["ret_24_z"].to_numpy())
    assert set(SIGNED) < set(ENTRY_FEATURES)


#!-- planted signal
def _planted(n_per_year: int = 400, seed: int = 0) -> Dataset:
    rng = np.random.default_rng(seed)
    rows = []
    for y in range(2013, 2021):
        t0 = datetime(y, 1, 10, tzinfo=UTC)
        for i in range(n_per_year):
            f = {c: rng.normal() for c in ENTRY_FEATURES}
            good_a = f["vol_ratio"] > 0
            rows.append({"proposal_id": f"{y}-{i}", "kind": "real", "symbol": "EURJPY",
                         "time": t0 + timedelta(hours=12 * i), "year": y,
                         "end_time": t0 + timedelta(hours=12 * i + 6), **f,
                         "r:A": (0.5 if good_a else -0.5) + rng.normal(0, 0.3),
                         "r:B": (-0.5 if good_a else 0.5) + rng.normal(0, 0.3)})
    df = pl.DataFrame(rows).with_columns(pl.col("time", "end_time").dt.cast_time_unit("us"))
    return Dataset(None, ["A", "B"], df)


@pytest.mark.parametrize("model", ["gbm", "ridge"])
def test_planted_signal_is_found(model):
    res = run_bandit(_planted(), BanditConfig(baseline="planted", kinds=("real",), model=model))
    s = {r["variant"]: r for r in res.summary().iter_rows(named=True)}
    assert abs(s["best_fixed"]["net_r"]) < 0.1
    assert s["select"]["net_r"] > 0.3 and s["select"]["t_diff"] > 5
    assert s["gate"]["t_gap"] > 5                                     # accepted beat declined
    assert res.folds["test_year"].to_list() == list(range(2016, 2021))
    assert any("better" in c for c in res.conclusions())


def test_purge_drops_trades_open_at_the_test_year():
    ds = _planted(50)
    # half of 2015's trades still open on 1 Jan 2016 (purging all of them would leave too few training years)
    open_late = (pl.col("year") == 2015) & (pl.col("proposal_id").str.split("-").list.get(1).cast(pl.Int32) >= 25)
    late = ds.rows.with_columns(pl.when(open_late).then(datetime(2016, 1, 5, tzinfo=UTC))
                                .otherwise(pl.col("end_time")).alias("end_time"))
    res = run_bandit(Dataset(None, ds.policies, late), BanditConfig(baseline="x", kinds=("real",), model="ridge"))
    f = res.folds.filter(pl.col("test_year") == 2016)
    assert f["n_train"][0] == 50 * 3 - 25                             # the open 2015 trades are purged


#!-- random walk: nothing to find
@pytest.fixture(scope="module")
def walk() -> BanditResults:
    cfg = BaselineConfig(data="synthetic", synthetic_years=(2017, 2021), random_seeds=1,
                         policies=({"kind": "fixed", "tp_r": 2.0}, {"kind": "trail_only", "trail": "wide"},
                                   {"kind": "breakeven_trail"}))
    base = run_study(None, cfg)
    ds = build_dataset(base)
    assert set(ds.rows["kind"].unique()) == {"real", "random"}
    return run_bandit(ds, BanditConfig(baseline=cfg.hash, model="ridge"))


def test_random_walk_shows_no_skill(walk, tmp_path):
    s = walk.summary()
    sel = s.filter(pl.col("variant") == "select")
    assert (sel["t_diff"].abs() < 3).all()
    gaps = s.filter(pl.col("gap").is_not_null())
    assert (gaps["t_gap"] < 3).all()
    assert set(walk.decisions["action"].unique()) <= {"fixed[2R]", "trail_only[wide]", "breakeven_trail[1R,mid]",
                                                       DECLINE}
    back = BanditResults.load(walk.save(tmp_path))
    assert back.decisions.equals(walk.decisions) and back.cfg == walk.cfg
    assert (tmp_path / walk.cfg.hash / "brief.md").exists()
