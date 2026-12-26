from __future__ import annotations

import itertools
from datetime import date

import numpy as np
import plotly.graph_objects as go
import polars as pl
import pytest

from fxtlab.research import plots
from fxtlab.research.components.backtests import SimpleBacktest
from fxtlab.research.components.cv import WalkForward
from fxtlab.research.components.labelers import TripleBarrierLabeler
from fxtlab.research.components.models import GBMModel, LogisticModel, ModelConfig, TakeAllModel
from fxtlab.research.components.sizers import AbovePriorSizer, TakeAllSizer
from fxtlab.research.core import ComponentError, component, components, preview
from fxtlab.research.harness import daily_pnl, evaluate, make_dataset, weighted_auc

BT = SimpleBacktest()


def test_take_all_is_the_strategy(ds):
    ev = evaluate(ds, cv=WalkForward(), model=TakeAllModel(), sizer=TakeAllSizer(), backtest=BT)
    p = ev.predictions
    assert p.height == sum(len(f.test) for f in ev.folds) and (p["size"] == 1).all()
    s = ev.summary()
    assert s["label"].to_list() == ["2019", "2020", "2021", "all"]
    allrow = s.filter(pl.col("label") == "all").row(0, named=True)
    assert allrow["net_bp"] == pytest.approx(((p["ret"] - p["cost"]).mean()) * 1e4)
    assert allrow["clf_auc"] == pytest.approx(0.5)
    assert allrow["n_trades"] == p.height


def test_models_evaluate(ds):
    for model in (LogisticModel(), GBMModel()):
        ev = evaluate(ds, cv=WalkForward(), model=model, sizer=AbovePriorSizer(), backtest=BT)
        p = ev.predictions
        assert p["prob"].is_between(0, 1).all()
        assert ((p["size"] > 0) == (p["prob"] > p["prior"])).all()
        assert set(ev.configs()) == {"labels", "weights", "features.baseline", "cv", "model", "sizer",
                                     "backtest"}
        # random-walk data: no real skill
        assert 0.4 < ev.metrics.filter((pl.col("name") == "clf_auc") & pl.col("fold").is_null())["value"][0] < 0.65


def test_compatibility_is_checked_before_running(chain, hourly_years):
    ev, lab, w, f = chain
    reg = preview(TripleBarrierLabeler(scan_interval=None, target="return"), bars={"1HOUR": hourly_years},
                  upstream={"events": ev})
    ds_reg = make_dataset(reg, w)
    with pytest.raises(ComponentError, match="accepts"):
        evaluate(ds_reg, cv=WalkForward(), model=LogisticModel(), sizer=TakeAllSizer(), backtest=BT)
    with components.scoped():
        class _Score(ModelConfig):
            outputs = ("score",)
        Score = component("model", "toy_score", 1)(type("ToyScore", (_Score,), {}))
        with pytest.raises(ComponentError, match="needs"):
            evaluate(make_dataset(lab, w), cv=WalkForward(), model=Score(), sizer=AbovePriorSizer(), backtest=BT)


def test_weighted_auc_matches_pairs():
    rng = np.random.default_rng(4)
    y = (rng.random(200) < 0.4).astype(float)
    s = np.round(rng.random(200), 1)                 # ties on purpose
    w = rng.uniform(0.2, 2, 200)
    num = den = 0.0
    for i, j in itertools.product(np.where(y == 1)[0], np.where(y == 0)[0]):
        den += w[i] * w[j]
        num += w[i] * w[j] * (1.0 if s[i] > s[j] else 0.5 if s[i] == s[j] else 0.0)
    assert weighted_auc(y, s, w) == pytest.approx(num / den)


def test_daily_pnl_books_weekends_on_monday():
    from datetime import UTC, datetime
    t = pl.DataFrame({"t1": [datetime(2020, 1, 3, 12, tzinfo=UTC), datetime(2020, 1, 4, 9, tzinfo=UTC),
                             datetime(2020, 1, 8, tzinfo=UTC)],
                      "size": [1.0, 1.0, 1.0], "net": [0.1, 0.2, 0.3]})
    d = daily_pnl(t)
    assert d["day"].to_list() == [date(2020, 1, 3), date(2020, 1, 6), date(2020, 1, 7), date(2020, 1, 8)]
    assert d["net"].to_list() == pytest.approx([0.1, 0.2, 0.0, 0.3])


def test_plots(chain, ds, hourly_years):
    ev, lab, w, f = chain
    e1 = evaluate(ds, cv=WalkForward(), model=TakeAllModel(), sizer=TakeAllSizer(), backtest=BT)
    e2 = evaluate(ds, cv=WalkForward(), model=LogisticModel(), sizer=AbovePriorSizer(), backtest=BT)
    some = lab.frame.filter(pl.col("status") == "ok")["event_id"][3]
    figs = [plots.price_events(hourly_years[:2000], ev.frame.filter(pl.col("t0") < hourly_years["time"][2000])),
            plots.label_outcomes(lab.frame), plots.barrier_box(lab.frame, hourly_years, some),
            plots.uniqueness_hist(w.frame), plots.folds_timeline(e1), plots.cumulative_pnl([e1, e2]),
            plots.fold_bars({"take all": e1, "logistic": e2}, "net_bp")]
    assert all(isinstance(fig, go.Figure) and len(fig.data) > 0 for fig in figs)
    cmp = plots.cv_folds(ds, {"expanding": WalkForward(),
                              "rolling 1y": WalkForward(window={"type": "rolling", "years": 1}).folds(ds)})
    assert len(cmp.data) == 2 * 2 * 3                                    # train + test, 2 schemes, 3 folds
    assert list(cmp.layout.yaxis.categoryarray)[:2] == ["2019 · expanding", "2019 · rolling 1y"]


def test_v1_style_figures(chain, hourly_years):
    from datetime import timedelta

    from fxtlab.research.components.samplers import CusumSampler, cusum_trace
    from fxtlab.research.components.samplers.base import close_times
    ev, lab, _, _ = chain
    cfg = lab.config
    start = hourly_years["time"][3000]
    end = start + timedelta(days=10)
    bands = cfg.bands(hourly_years)
    assert {"t", "vol", "upper", "lower"} <= set(bands.columns)
    fig = plots.labels_figure(lab.frame, hourly_years, bands=bands, start=start, end=end)
    names = {t.name for t in fig.data}
    assert {"upper barrier", "lower barrier", "vertical barrier", "upper band", "lower band"} <= names
    assert fig.layout.xaxis.rangebreaks                                         # weekends collapsed from the data
    some = lab.frame.filter(pl.col("status") == "ok")["event_id"][5]
    assert len(plots.event_figure(lab.frame, hourly_years, some, bands=bands).data) > 3
    trace = cusum_trace(close_times(hourly_years, timedelta(hours=1)), CusumSampler())
    fig = plots.cusum_figure(hourly_years, trace, ev.frame, 3.0, start=start, end=end)
    assert {"S⁺", "S⁻", "z", "fire"} <= {t.name for t in fig.data}
    assert len(plots.gap_breaks(hourly_years["time"][:500])) >= 2
    assert len(plots.price_events(hourly_years, ev.frame, start=start, end=end, kind="candles").data) >= 2
