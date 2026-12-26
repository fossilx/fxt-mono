""" cv, models, sizers, backtests: each kind on its own. """
from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from fxtlab.research.components.backtests import SimpleBacktest
from fxtlab.research.components.cv import WalkForward
from fxtlab.research.components.models import FitData, GBMModel, LogisticModel, TakeAllModel, model_inputs
from fxtlab.research.components.sizers import AbovePriorSizer, TakeAllSizer, ThresholdSizer
from fxtlab.research.components.train_windows import ExpandingWindow, RollingWindow, WindowRows, train_window
from fxtlab.research.core import components
from fxtlab.research.pipeline.run import _lockbox_cv
from fxtlab.research.harness.metrics import weighted_auc


def test_registered():
    names = {e["typeid"] for e in components.catalog()}
    assert {"cv/walk_forward@1", "model/take_all@1", "model/logistic@1", "model/gbm@1", "sizer/take_all@1",
            "sizer/threshold@1", "sizer/above_prior@1", "backtest/simple@1", "train_window/expanding@1",
            "train_window/rolling@1"} <= names


# --- cv ---------------------------------------------------------------------------------------


def test_walk_forward_is_purged_and_forward(ds):
    folds = WalkForward().folds(ds)
    assert [f.label for f in folds] == ["2019", "2020", "2021"]
    f = ds.frame
    for fold in folds:
        test_start = f[fold.test]["life_start"].min()
        assert f[fold.train]["life_end"].max() <= test_start            # nothing reaches into the test block
        assert f[fold.train]["t0"].max() < f[fold.test]["t0"].min()
        assert fold.purged > 0
        assert set(f[fold.test]["t0"].dt.year()) == {int(fold.label)}
    assert len(folds[2].train) > len(folds[0].train)                    # expanding window


def test_walk_forward_options(ds):
    assert [f.label for f in WalkForward(lockbox_year=2021).folds(ds)] == ["2019", "2020"]
    assert [f.label for f in WalkForward(first_test_year=2021).folds(ds)] == ["2021"]
    assert [f.label for f in WalkForward(min_train_years=2).folds(ds)] == ["2020", "2021"]
    assert [f.label for f in WalkForward(first_test_year=2016).folds(ds)] == ["2019", "2020", "2021"]


# --- training windows -------------------------------------------------------------------------


def _train_years(ds, fold) -> set[int]:
    return set(ds.frame[fold.train]["t0"].dt.year())


def test_rolling_window_keeps_the_last_years(ds):
    expanding = WalkForward().folds(ds)
    rolling = WalkForward(window=RollingWindow(years=1)).folds(ds)
    assert [f.label for f in rolling] == [f.label for f in expanding]
    f = ds.frame
    for e, r in zip(expanding, rolling, strict=True):
        assert np.array_equal(r.test, e.test)
        assert _train_years(ds, r) == {int(r.label) - 1}
        assert set(r.train) <= set(e.train)
        assert f[r.train]["life_end"].max() <= f[r.test]["life_start"].min()   # still purged
    assert np.array_equal(rolling[0].train, expanding[0].train)               # one year of data: the same
    assert len(rolling[2].train) < len(expanding[2].train)
    assert abs(len(rolling[2].train) - len(rolling[1].train)) < 0.3 * len(rolling[1].train)   # fixed length


def test_rolling_window_longer_than_the_data_is_expanding(ds):
    a, b = WalkForward().folds(ds), WalkForward(window={"type": "rolling", "years": 10}).folds(ds)
    assert all(np.array_equal(x.train, y.train) for x, y in zip(a, b, strict=True))


def test_expanding_window_keeps_old_hashes():
    # cv/walk_forward@1 configs recorded before windows existed (eurjpy_rerun specs)
    assert WalkForward(first_test_year=2016, lockbox_year=2024).config_hash() == "3f07feb6c8a4"
    assert WalkForward().config_hash() == WalkForward(window="expanding").config_hash() == "7f68ce9f4989"
    assert "window" not in WalkForward().payload()
    rolling = WalkForward(window=RollingWindow(years=2))
    assert rolling.payload()["window"] == {"type": "train_window/rolling@1", "years": 2}
    assert rolling.config_hash() != WalkForward().config_hash()
    assert rolling.config_hash() != WalkForward(window=RollingWindow(years=3)).config_hash()


@pytest.mark.parametrize("value", [RollingWindow(years=2), {"type": "rolling", "years": 2},
                                   {"type": "rolling@1", "years": 2}, {"type": "train_window/rolling@1", "years": 2}])
def test_window_forms(value):
    cv = WalkForward(window=value)
    assert cv.window == RollingWindow(years=2)
    assert components.from_payload(cv.typeid(), cv.payload()) == cv
    assert components.from_payload(WalkForward().typeid(), WalkForward().payload()) == WalkForward()
    assert train_window("expanding") == ExpandingWindow()


@pytest.mark.parametrize(("value", "match"), [
    ("sideways", "unknown training window"),
    ({"years": 2}, "needs a 'type'"),
    ({"type": "rolling"}, "years"),
    ({"type": "rolling", "years": 0}, "greater than or equal"),
    ({"type": "rolling", "years": 2, "months": 3}, "months"),
    ("sampler/cusum", "isn't a training window"),
])
def test_window_errors(value, match):
    with pytest.raises(ValueError, match=match):
        WalkForward(window=value)


def test_window_mask_shape_is_checked():
    rows = WindowRows(np.zeros(3, "datetime64[s]"), np.array([2018, 2019, 2020]), np.array(["A"] * 3), 2021,
                      np.datetime64("2021-01-01"))
    assert RollingWindow(years=2).mask(rows).tolist() == [False, True, True]
    assert ExpandingWindow().mask(rows).all()


def test_lockbox_cv_keeps_the_window(ds):
    cv = _lockbox_cv(WalkForward(lockbox_year=2021, window=RollingWindow(years=1)))
    assert cv.window == RollingWindow(years=1)
    (fold,) = cv.folds(ds)
    assert fold.label == "2021" and _train_years(ds, fold) == {2020}
    (full,) = _lockbox_cv(WalkForward(lockbox_year=2021)).folds(ds)
    assert _train_years(ds, full) == {2018, 2019, 2020}


# --- models -----------------------------------------------------------------------------------


def _signal(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 3))
    X[rng.random(n) < 0.05, 2] = np.nan
    p = 1 / (1 + np.exp(-(1.5 * X[:, 0] - 1.0 * X[:, 1])))
    y = (rng.random(n) < p).astype(float)
    return FitData(X, y, rng.uniform(0.5, 1.5, n), ("a", "b", "c"))


def test_take_all_is_the_weighted_base_rate():
    d = _signal()
    p = TakeAllModel().fit(d)(d.X)["prob"]
    assert np.allclose(p, np.average(d.y, weights=d.w))


@pytest.mark.parametrize("model", [LogisticModel(), GBMModel(min_data_in_leaf=20)])
def test_models_learn_a_signal_and_are_deterministic(model):
    train, test = _signal(seed=1), _signal(seed=2)
    p1 = model.fit(train)(test.X)["prob"]
    p2 = model.fit(train)(test.X)["prob"]
    assert np.array_equal(p1, p2)
    assert weighted_auc(test.y, p1, test.w) > 0.75
    assert ((p1 > 0) & (p1 < 1)).all()


def test_logistic_coefficients_point_the_right_way():
    pred = LogisticModel().fit(_signal())
    assert pred.coef["a"] > 0 > pred.coef["b"]


def test_signed_features_are_side_aligned(ds):
    rows = np.arange(50)
    X, names = model_inputs(ds, rows, LogisticModel())
    X0, _ = model_inputs(ds, rows, LogisticModel(side_inputs="none"))
    side = ds.frame[rows]["side"].to_numpy()
    i, j = names.index("ret_24b"), names.index("vol_24b")
    assert np.allclose(np.nan_to_num(X[:, i]), np.nan_to_num(X0[:, i] * side))
    assert np.allclose(np.nan_to_num(X[:, j]), np.nan_to_num(X0[:, j]))   # unsigned: unchanged
    assert names[-1] == "side"


# --- sizers -----------------------------------------------------------------------------------


def test_sizers():
    preds = pl.DataFrame({"prob": [0.2, 0.4, 0.6]})
    assert TakeAllSizer(cap=2).size(preds, 0.5).tolist() == [2, 2, 2]
    assert ThresholdSizer(threshold=0.5).size(preds, 0.1).tolist() == [0, 0, 1]
    assert AbovePriorSizer().size(preds, 0.3).tolist() == [0, 1, 1]
    assert TakeAllSizer.needs == () and ThresholdSizer.needs == ("prob",)


# --- backtest ---------------------------------------------------------------------------------


def test_simple_backtest_costs():
    rows = pl.DataFrame({"symbol": ["EURJPY", "EURUSD", "EURUSD"], "size": [1.0, 0.5, 0.0],
                         "ret": [0.002, -0.001, 0.003], "entry_cost": [1e-5, 2e-5, None],
                         "exit_cost": [3e-5, 4e-5, None], "mid_t0": [120.0, 1.1, 1.1]})
    t = SimpleBacktest(slippage_pips=0.2, commission_bp=0.5).run_trades(rows)
    jpy = 1e-5 + 3e-5 + 2 * 0.2 * 0.01 / 120.0 + 0.5e-4
    usd = 2e-5 + 4e-5 + 2 * 0.2 * 0.0001 / 1.1 + 0.5e-4
    assert t["cost"].to_list() == pytest.approx([jpy, usd, 0.0])
    assert t["net"].to_list() == pytest.approx([0.002 - jpy, 0.5 * (-0.001 - usd), 0.0])
    assert t["gross"].to_list() == pytest.approx([0.002, -0.0005, 0.0])
    with pytest.raises(ValueError, match="no quote"):
        SimpleBacktest().run_trades(rows.with_columns(pl.lit(1.0).alias("size")))
