""" research group `manual`: currency strength indices on synthetic pair bars. """
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlake.paths import Lake, LakeKey
from fxtlab.apps.research.manual.common.strength import (
    DXY_WEIGHTS, MAJORS, StrengthConfig, build, built_years, contributions, leg_share, levels, load_closes,
    load_strength, pair_legs, pair_returns, pairs_for, strength_returns, trend_z, weighted_returns,
)

CCY = list(MAJORS)
#: the 28 majors pairs, named the market way (base first)
PAIRS = sorted({
    "EURUSD", "EURJPY", "EURGBP", "EURCHF", "EURAUD", "EURCAD", "EURNZD",
    "USDJPY", "USDCHF", "USDCAD", "GBPUSD", "AUDUSD", "NZDUSD",
    "GBPJPY", "CHFJPY", "AUDJPY", "CADJPY", "NZDJPY",
    "GBPCHF", "GBPAUD", "GBPCAD", "GBPNZD",
    "AUDCHF", "CADCHF", "NZDCHF", "AUDCAD", "AUDNZD", "NZDCAD",
})


def _values(n_bars: int, seed: int = 0) -> np.ndarray:
    """ Log value per currency per bar (random walks). """
    return np.cumsum(np.random.default_rng(seed).normal(0, 1e-3, (n_bars, len(CCY))), axis=0)


def _closes(v: np.ndarray, t0: datetime) -> pl.DataFrame:
    n = v.shape[0]
    time = pl.datetime_range(t0, t0 + timedelta(hours=n - 1), "1h", time_unit="ms", time_zone="UTC", eager=True)
    return pl.DataFrame({"time": time, **{p: np.exp(v[:, CCY.index(p[:3])] - v[:, CCY.index(p[3:])]) for p in PAIRS}})


def _true(v: np.ndarray, basket: str) -> np.ndarray:
    dv = np.diff(v, axis=0)
    dv = dv - dv.mean(axis=1, keepdims=True)
    return dv * (len(CCY) / (len(CCY) - 1) if basket == "others" else 1.0)


def test_pairs_for_keeps_only_listed_currencies():
    assert len(PAIRS) == 28
    assert pairs_for(CCY, [*PAIRS, "USDSEK", "XAUUSD", "EURUSD"]) == PAIRS


@pytest.mark.parametrize("basket", ["all", "others"])
def test_least_squares_recovers_currency_moves(basket):
    v = _values(300)
    s = strength_returns(pair_returns(_closes(v, datetime(2024, 1, 8, tzinfo=UTC))), StrengthConfig(basket=basket))
    assert np.allclose(s.select(CCY).to_numpy()[1:], _true(v, basket), atol=1e-12)
    assert s["fit_rms_bp"].drop_nulls().max() < 1e-6
    assert (s["pairs"][1:] == 28).all() and (s["EUR_pairs"][1:] == 7).all()


def test_missing_pairs_same_answer_and_too_few_pairs_is_none():
    v = _values(200, seed=1)
    r = pair_returns(_closes(v, datetime(2024, 1, 8, tzinfo=UTC)))
    r = r.with_columns(pl.lit(None, dtype=pl.Float64).alias("GBPJPY"),
                       pl.when(pl.int_range(pl.len()) % 2 == 0).then(None).otherwise(pl.col("EURUSD")).alias("EURUSD"))
    s = strength_returns(r, StrengthConfig(basket="all"))
    assert np.allclose(s.select(CCY).to_numpy()[1:], _true(v, "all"), atol=1e-12)

    # NZD down to 4 pairs: below min_pairs=5 -> None; the others still fit exactly
    r2 = r.with_columns(pl.lit(None, dtype=pl.Float64).alias(p) for p in ("NZDUSD", "NZDJPY", "NZDCHF"))
    s2 = strength_returns(r2, StrengthConfig(basket="all"))
    assert s2["NZD"].null_count() == s2.height
    assert (s2["NZD_pairs"] == 0).all()
    assert s2["fit_rms_bp"].drop_nulls().max() < 1e-6


def test_weighted_dxy_proxy_matches_formula():
    v = _values(50, seed=2)
    r = pair_returns(_closes(v, datetime(2024, 1, 8, tzinfo=UTC)))
    w = weighted_returns(r, "USD", DXY_WEIGHTS)["USD_w"].to_numpy()[1:]
    dv = np.diff(v, axis=0)
    usd = CCY.index("USD")
    expect = sum(wt * (dv[:, usd] - dv[:, CCY.index(c)]) for c, wt in DXY_WEIGHTS.items() if c != "SEK")
    assert np.allclose(w, expect / (1 - DXY_WEIGHTS["SEK"]))


def test_contributions_and_levels():
    v = _values(100, seed=3)
    r = pair_returns(_closes(v, datetime(2024, 1, 8, tzinfo=UTC)))
    c = contributions(r, "JPY", CCY)
    assert c.height == 7 and set(c["counter"]) == set(CCY) - {"JPY"}
    dv = v[-1] - v[0]
    row = c.filter(pl.col("counter") == "EUR").row(0, named=True)
    assert row["pair"] == "EURJPY"
    assert row["move_bp"] == pytest.approx((dv[CCY.index("JPY")] - dv[CCY.index("EUR")]) * 1e4)
    assert c["share"].abs().sum() == pytest.approx(1.0)

    s = strength_returns(r, StrengthConfig(basket="all"))
    lvl = levels(s, CCY)
    assert lvl["EUR"][0] == pytest.approx(100.0)
    assert np.log(lvl["EUR"][-1] / 100) == pytest.approx(_true(v, "all")[:, 0].sum())


def test_trend_z_is_causal():
    s = strength_returns(pair_returns(_closes(_values(400, seed=4), datetime(2024, 1, 8, tzinfo=UTC))),
                         StrengthConfig())
    z1 = trend_z(s, CCY, 24)
    s2 = s.with_columns(pl.when(pl.int_range(pl.len()) >= 300).then(0.05).otherwise(pl.col("EUR")).alias("EUR"))
    z2 = trend_z(s2, CCY, 24)
    assert z1["EUR"][:300].equals(z2["EUR"][:300])
    assert z1["EUR"][250] is not None


@pytest.mark.parametrize("basket", ["all", "others"])
def test_pair_legs_add_up_to_the_pair(basket):
    v = _values(200, seed=6)
    r = pair_returns(_closes(v, datetime(2024, 1, 8, tzinfo=UTC)))
    cfg = StrengthConfig(basket=basket)
    legs = pair_legs(strength_returns(r, cfg), r, "EURJPY", cfg).slice(1)
    dv = np.diff(v, axis=0)
    dv = dv - dv.mean(axis=1, keepdims=True)
    assert np.allclose(legs["base_leg"].to_numpy(), dv[:, CCY.index("EUR")], atol=1e-12)
    assert np.allclose(legs["quote_leg"].to_numpy(), -dv[:, CCY.index("JPY")], atol=1e-12)
    assert legs["resid"].abs().max() < 1e-12


def test_leg_share_is_one_when_only_the_quote_moves():
    v = np.zeros((100, len(CCY)))
    v[:, CCY.index("JPY")] = np.linspace(0, -0.02, 100)              # only the yen moves
    r = pair_returns(_closes(v, datetime(2024, 1, 8, tzinfo=UTC)))
    cfg = StrengthConfig(basket="all")
    legs = pair_legs(strength_returns(r, cfg), r, "EURJPY", cfg)
    sh = leg_share(legs, "1d", leg="quote_leg")["share"].drop_nulls()
    # all-basket strengths: JPY moves -7/8 of the step, every other currency +1/8
    assert sh.min() == pytest.approx(7 / 8) and sh.max() == pytest.approx(7 / 8)


#!-- storage
@pytest.fixture
def lake(tmp_path) -> Lake:
    lk = Lake(root=tmp_path / "lake")
    v = _values(2 * 24 * 10, seed=5)
    halves = {2023: (v[:240], datetime(2023, 12, 21, tzinfo=UTC)), 2024: (v[240:], datetime(2024, 1, 1, tzinfo=UTC))}
    for year, (vv, t0) in halves.items():
        closes = _closes(vv, t0)
        for p in PAIRS:
            path = lk.derived.file(LakeKey(source="dukascopy", market="forex", symbol=p, interval="1HOUR", year=year))
            path.parent.mkdir(parents=True)
            closes.select("time", pl.col(p).alias("mid_close")).write_parquet(path)
    return lk


def test_build_and_load_round_trip(lake, tmp_path):
    from fxtlake.core.io.partitioned import PartitionedDir
    from fxtlab.apps.research.manual.common.strength import StrengthKey

    out = PartitionedDir(tmp_path / "strength", StrengthKey)
    cfg = StrengthConfig()
    assert len(build(lake, out, cfg, [2023, 2024])) == 2
    assert built_years(out, cfg) == [2023, 2024]
    assert build(lake, out, cfg, [2023, 2024]) == []                       # kept
    meta = json.loads((out.root / f"config={cfg.hash}" / "config.json").read_text())
    assert meta["hash"] == cfg.hash and meta["config"]["basket"] == "others"

    stored = load_strength(out, cfg, [2023, 2024])
    direct = strength_returns(pair_returns(load_closes(lake, cfg, [2023, 2024])), cfg)
    assert stored.height == direct.height
    first_2024 = stored.filter(pl.col("time").dt.year() == 2024).row(0, named=True)
    assert first_2024["EUR"] is not None                                    # bridged from 2023's last close
    assert np.allclose(stored.select(CCY).to_numpy()[1:], direct.select(CCY).to_numpy()[1:])
    assert built_years(out, StrengthConfig(basket="all")) == []             # other config, other hash
    assert StrengthConfig(basket="all").hash != cfg.hash
