import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="examples/p04_evaluation")


@app.cell
def _():
    import marimo as mo
    import polars as pl

    import fxtlab.research.components  # noqa: F401  (registers every component)
    from fxtlab.research import plots
    from fxtlab.research.components.backtests import SimpleBacktest
    from fxtlab.research.components.cv import WalkForward
    from fxtlab.research.components.features import BaselineFeatures
    from fxtlab.research.components.labelers import TripleBarrierLabeler
    from fxtlab.research.components.models import GBMModel, LogisticModel, TakeAllModel
    from fxtlab.research.components.samplers import CusumSampler
    from fxtlab.research.components.sizers import AbovePriorSizer, TakeAllSizer
    from fxtlab.research.components.weightings import UniquenessWeights
    from fxtlab.research.core import Bars, SymbolKey, preview
    from fxtlab.research.harness import QUOTE_COLUMNS, evaluate, make_dataset
    from fxtlab.research.sources import LakeSource
    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import choices
    from fxtlab.apps.research.examples.p04_evaluation import PROJECT
    return (
        AbovePriorSizer,
        Bars,
        BaselineFeatures,
        CusumSampler,
        GBMModel,
        LakeSource,
        LogisticModel,
        PROJECT,
        QUOTE_COLUMNS,
        SimpleBacktest,
        SymbolKey,
        TakeAllModel,
        TakeAllSizer,
        TripleBarrierLabeler,
        UniquenessWeights,
        WalkForward,
        choices,
        evaluate,
        get_lake,
        make_dataset,
        mo,
        pl,
        plots,
        preview,
    )


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: a strategy, end to end

    **Strategy:** trade CUSUM fires (sampler) in the direction they fired (side rule `follow`),
    managed by a triple barrier (labeler). **Question:** is there an edge after costs, and does a
    meta-model choosing *which* fires to take do better than taking them all?

    Stages: **1** target data · **2** pipeline steps · **3** dataset · **4** evaluation.
    Everything runs in memory; nothing is stored.
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 1 · Target data
    """)
    return


@app.cell
def _(choices, get_lake, mo):
    lake = get_lake()
    _opts = choices(lake, "symbol", "derived", source="dukascopy", market="forex", interval="1HOUR")
    mo.stop(not _opts, mo.md("**No 1HOUR bars in the lake.** Build bars first."))
    symbol = mo.ui.dropdown(options=_opts, value=_opts[0], label="symbol", searchable=True)
    symbol
    return lake, symbol


@app.cell
def _(choices, lake, mo, symbol):
    _opts = [str(y) for y in choices(lake, "year", "derived", source="dukascopy", market="forex",
                                     symbol=symbol.value, interval="1HOUR")]
    years = mo.ui.multiselect(options=_opts, value=_opts[-4:], label="years (3+ for walk-forward)")
    years
    return (years,)


@app.cell
def _(Bars, LakeSource, QUOTE_COLUMNS, SymbolKey, choices, lake, mo, pl, symbol, years):
    mo.stop(len(years.value) < 2, mo.md("Pick at least 2 years (3+ recommended)."))
    src = LakeSource(lake)
    ds_key = SymbolKey(source="dukascopy", market="forex", symbol=symbol.value)
    sel_years = tuple(sorted(int(y) for y in years.value))
    quotes = src.load(Bars("1HOUR", QUOTE_COLUMNS[1:]), ds_key).frame.filter(
        pl.col("time").dt.year().is_in(list(sel_years)))
    _m1 = {int(y) for y in choices(lake, "year", "derived", source="dukascopy", market="forex",
                                   symbol=symbol.value, interval="1MIN")}
    scan = "1MIN" if set(sel_years) <= _m1 else None
    mo.md(f"`{ds_key}` · {quotes.height:,} hourly bars · touch scan on **{scan or '1HOUR'}** bars")
    return ds_key, quotes, scan, sel_years, src


@app.cell
def _(mo):
    h = mo.ui.slider(1.0, 6.0, step=0.25, value=3.0, label="CUSUM h", show_value=True)
    k = mo.ui.slider(0.25, 3.0, step=0.25, value=1.0, label="barrier k", show_value=True)
    n_bars = mo.ui.slider(6, 120, step=6, value=48, label="vertical barrier (bars)", show_value=True)
    rule = mo.ui.dropdown(options=["follow", "fade"], value="follow", label="side rule")
    mo.hstack([h, k, n_bars, rule])
    return h, k, n_bars, rule


@app.cell
def _(CusumSampler, ds_key, h, plots, preview, quotes, sel_years, src):
    events = preview(CusumSampler(h=h.value), source=src, dataset=ds_key, years=sel_years)
    plots.price_events(quotes, events.frame, title=f"{ds_key.symbol} · {events.config.label()}")
    return (events,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 2 · Pipeline steps
    """)
    return


@app.cell
def _(TripleBarrierLabeler, ds_key, events, k, mo, n_bars, plots, preview, rule, scan, sel_years, src):
    labels = preview(TripleBarrierLabeler(k=k.value, vertical_bars=n_bars.value, side_rule=rule.value,
                                          scan_interval=scan),
                     source=src, dataset=ds_key, years=sel_years, upstream={"events": events})
    mo.vstack([mo.md(f"### Labels · `{labels.frame['strategy_id'][0]}`"), plots.label_outcomes(labels.frame)])
    return (labels,)


@app.cell
def _(labels, mo, pl):
    _ids = labels.frame.filter(pl.col("status") == "ok")["event_id"].to_list()
    event_pick = mo.ui.dropdown(options=_ids[:500], value=_ids[0] if _ids else None, label="event",
                                searchable=True)
    event_pick
    return (event_pick,)


@app.cell
def _(event_pick, labels, mo, plots, quotes):
    mo.stop(event_pick.value is None)
    plots.barrier_box(labels.frame, quotes, event_pick.value)
    return


@app.cell
def _(UniquenessWeights, ds_key, labels, mo, plots, preview, sel_years, src):
    weights = preview(UniquenessWeights(), source=src, dataset=ds_key, years=sel_years,
                      upstream={"labels": labels})
    mo.vstack([mo.md("### Weights"), plots.uniqueness_hist(weights.frame)])
    return (weights,)


@app.cell
def _(BaselineFeatures, ds_key, mo, preview, sel_years, src):
    features = preview(BaselineFeatures(), source=src, dataset=ds_key, years=sel_years)
    mo.md(f"### Features · {len(features.config.names())} per bar · {len(features):,} stored values")
    return (features,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 3 · Dataset
    """)
    return


@app.cell
def _(features, labels, make_dataset, mo, quotes, weights):
    ds = make_dataset(labels, weights, [features], quotes=quotes)
    mo.vstack([mo.md(f"{len(ds):,} labels · target **{ds.target_kind}** · {len(ds.features)} features"),
               mo.ui.table(ds.describe(), selection=None)])
    return (ds,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 4 · Evaluation

    Purged walk-forward: each year is tested by a model trained on every earlier year, minus the
    labels whose life reaches into the test year. `take_all` is the strategy itself (every fire,
    full size); the models take a fire only when its predicted probability beats the training base
    rate. All after spread, slippage and commission.
    """)
    return


@app.cell
def _(AbovePriorSizer, GBMModel, LogisticModel, SimpleBacktest, TakeAllModel, TakeAllSizer, WalkForward,
      ds, evaluate, mo, plots):
    cv, bt = WalkForward(), SimpleBacktest()
    evals = {
        "take all": evaluate(ds, cv=cv, model=TakeAllModel(), sizer=TakeAllSizer(), backtest=bt),
        "logistic": evaluate(ds, cv=cv, model=LogisticModel(), sizer=AbovePriorSizer(), backtest=bt),
        "gbm": evaluate(ds, cv=cv, model=GBMModel(), sizer=AbovePriorSizer(), backtest=bt),
    }
    mo.vstack([plots.folds_timeline(evals["take all"]),
               mo.md(" · ".join(repr(f) for f in evals["take all"].folds))])
    return (evals,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### Training windows

    The walk-forward's `window` setting is a `train_window` component: `expanding` (the default,
    every earlier year) or `rolling` (a fixed number of years before each test year). Purging
    happens on top of either. In a spec: `window = { type = "rolling", years = 2 }`.
    """)
    return


@app.cell
def _(mo):
    window_years = mo.ui.slider(1, 3, value=1, label="rolling window, years")
    window_years
    return (window_years,)


@app.cell
def _(AbovePriorSizer, GBMModel, SimpleBacktest, WalkForward, ds, evals, evaluate, mo, plots, window_years):
    _rolling = WalkForward(window={"type": "rolling", "years": window_years.value})
    _name = f"gbm, rolling {window_years.value}y"
    _ev = evaluate(ds, cv=_rolling, model=GBMModel(), sizer=AbovePriorSizer(), backtest=SimpleBacktest())
    mo.vstack([plots.cv_folds(ds, {"expanding": WalkForward(), f"rolling {window_years.value}y": _rolling}),
               plots.fold_bars({"gbm, expanding": evals["gbm"], _name: _ev}, "net_bp"),
               mo.md(f"cv config hashes: expanding `{WalkForward().config_hash()}` · "
                     f"rolling `{_rolling.config_hash()}`")])
    return


@app.cell
def _(evals, mo, pl):
    _cols = ["clf_auc", "n_trades", "gross_bp", "cost_bp", "net_bp", "hit_rate", "sharpe_ann", "max_dd_bp"]
    _rows = []
    for _name, _ev in evals.items():
        _s = _ev.summary().filter(pl.col("label") == "all")
        _rows.append(pl.DataFrame({"evaluation": [_name]}).hstack(
            _s.select([c for c in _cols if c in _s.columns])))
    mo.vstack([mo.md("### All folds"), mo.ui.table(pl.concat(_rows, how="diagonal"), selection=None)])
    return


@app.cell
def _(evals, mo, plots):
    mo.vstack([plots.cumulative_pnl(evals), plots.fold_bars(evals, "net_bp"), plots.fold_bars(evals, "clf_auc")])
    return


@app.cell
def _(evals, mo):
    pick = mo.ui.dropdown(options=list(evals), value="gbm", label="per-fold detail")
    pick
    return (pick,)


@app.cell
def _(evals, mo, pick):
    _ev = evals[pick.value]
    mo.vstack([mo.ui.table(_ev.summary(), selection=None),
               mo.md("config hashes: " + ", ".join(f"{r} `{h}`" for r, h in _ev.configs().items()))])
    return


if __name__ == "__main__":
    app.run()
