import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="pooled_pairs_process/eurjpy_rerun: training window")


@app.cell
def _():
    import marimo as mo
    import numpy as np
    import plotly.graph_objects as go
    import polars as pl

    from fxtlab.research import plots
    from fxtlab.research.core import Research, SymbolKey
    from fxtlab.research.harness import load_dataset
    from fxtlab.research.pipeline import ExperimentSpec, load_run, plan, run_experiment
    from fxtlab.research.registry import Registry, group_trials
    from fxtlab.research.sources import LakeSource
    from fxtlake.services import get_lake
    from fxtlab.apps.research.pooled_pairs_process.eurjpy_rerun import EXPERIMENTS, PROJECT
    return (
        EXPERIMENTS,
        ExperimentSpec,
        LakeSource,
        PROJECT,
        Registry,
        Research,
        SymbolKey,
        get_lake,
        go,
        group_trials,
        load_dataset,
        load_run,
        mo,
        np,
        pl,
        plan,
        plots,
        run_experiment,
    )


@app.cell
def _():
    #: the spec files: the control, the expanding-window GBM (n01) and the rolling one
    SPECS = {"take_all": "take_all.toml", "gbm": "gbm.toml", "gbm_rolling4y": "gbm_rolling4y.toml"}
    #: test years where the expanding GBM's selection was inverted / worked (results doc v1.1)
    EARLY, LATE = ("2016", "2017", "2018"), ("2019", "2020", "2021", "2022", "2023")
    return EARLY, LATE, SPECS


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: does the GBM improve because its training window grows?

    In the rerun (notebook `n01`), the GBM's selection was **inverted in 2017–2018** (the events
    it kept lost 2.5–3.4 bp more than the ones it dropped) and **worked from 2019** (kept beat
    dropped by 4–12 bp in 2019, 2020, 2022, 2023). With an expanding window, the later folds also
    train on more data: 1,719 rows for 2016, 5,937 for 2023. Two explanations:

    - **the window**: more (or older) training data makes the model better;
    - **the test years**: 2019 onwards are simply easier to filter (a regime).

    The trial `gbm_rolling4y.toml` is the same GBM with a **4-year rolling window**. The data starts
    in 2012, so the 2016 fold is the same in both runs (a check: the two GBMs must keep the same
    2016 events); every later fold trains on ~2,400 rows, about what the inverted 2017–2018 folds
    had. The reading was fixed before the run:

    | if, in 2019–2023, the rolling GBM's kept − dropped ... | then the late improvement comes from |
    |---|---|
    | falls to under half the expanding GBM's | the training window |
    | stays at half or more | the test years |
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 1. The specs

    Only the `cv` row differs between the two GBM trials: every stage that builds data is the
    same, so the rolling trial reuses all four artifacts.
    """)
    return


@app.cell
def _(EXPERIMENTS, ExperimentSpec, SPECS, mo, pl):
    specs = {k: ExperimentSpec.from_toml(EXPERIMENTS / f) for k, f in SPECS.items()}

    def _settings(c):
        return ", ".join(f"{k}={v}" for k, v in c.payload().items())

    _a, _b = specs["gbm"].configs(), specs["gbm_rolling4y"].configs()
    _diff = pl.DataFrame([
        {"role": r, "gbm": f"{_a[r].typeid()}  ({_settings(_a[r])})",
         "gbm_rolling4y": f"{_b[r].typeid()}  ({_settings(_b[r])})",
         "": "differs" if _a[r].config_hash() != _b[r].config_hash() else ""}
        for r in _a
    ])
    mo.vstack([
        mo.md("  \n".join(f"**{s.name}** · {s.purpose} · spec `{s.spec_hash()}` · cv `{s.configs()['cv'].config_hash()}`"
                          for s in specs.values())),
        mo.ui.table(_diff, selection=None),
        mo.accordion({"gbm_rolling4y.toml": mo.md(f"```toml\n{(EXPERIMENTS / SPECS['gbm_rolling4y']).read_text()}\n```")}),
    ])
    return (specs,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 2. The folds

    `pixi run research experiment plan gbm_rolling4y.toml --project pooled_pairs_process/eurjpy_rerun`
    should show 0 of 4 artifacts to build. Below, both CV schemes on the stored EURJPY dataset:
    the test blocks are the same; the rolling scheme's training spans stop growing.
    """)
    return


@app.cell
def _(LakeSource, PROJECT, Research, get_lake):
    paths = PROJECT.paths()
    source = LakeSource(get_lake())
    research = Research(paths.research)
    return paths, research, source


@app.cell
def _(SymbolKey, load_dataset, mo, pl, plan, plots, research, run_done, source, specs):
    _ = run_done
    _p = plan(specs["gbm_rolling4y"], research, source)
    mo.stop(bool(_p.missing()), mo.md(f"_{len(_p.missing())} of {len(_p.steps)} artifacts aren't built yet: "
                                      "run the control first (notebook n01 or the README's commands)_"))
    _s = specs["gbm_rolling4y"]
    ds = load_dataset(research, source, SymbolKey(source=_s.source, market=_s.market, symbol="EURJPY"),
                      labels=_p.key("EURJPY", "labels"), weights=_p.key("EURJPY", "weights"),
                      features=[_p.key("EURJPY", f"features.{f.name}") for f in _s.feature_configs()],
                      quote_interval=_s.quote_interval)
    schemes = {"expanding": specs["gbm"].configs()["cv"].folds(ds),
               "rolling 4y": specs["gbm_rolling4y"].configs()["cv"].folds(ds)}

    def _years(rows):
        y = ds.frame[rows]["t0"].dt.year()
        return f"{y.min()}–{y.max()}" if len(rows) else ""

    fold_table = pl.DataFrame([
        {"test": e.label, "expanding train": len(e.train), "expanding years": _years(e.train),
         "rolling train": len(r.train), "rolling years": _years(r.train), "same fold": bool(
             len(e.train) == len(r.train) and (e.train == r.train).all())}
        for e, r in zip(schemes["expanding"], schemes["rolling 4y"], strict=True)
    ])
    mo.vstack([plots.cv_folds(ds, schemes), mo.ui.table(fold_table, selection=None)])
    return (fold_table,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 3. Run

    `pixi run research experiment run gbm_rolling4y.toml --project pooled_pairs_process/eurjpy_rerun`

    The button records **one trial** (it counts towards the group's n_trials and the DSR). Pressing
    it again records a run with identical trades, which counts once. Never `--lockbox` here.
    """)
    return


@app.cell
def _(mo):
    run_button = mo.ui.run_button(label="run gbm_rolling4y (records a trial)")
    run_button
    return (run_button,)


@app.cell
def _(mo, paths, research, run_button, run_experiment, source, specs):
    # no mo.stop here: the cells below wait on `run_done`, and must still run when nothing was run
    run_done = []
    _out = mo.md("_not run from here; the sections below read the recorded runs_")
    if run_button.value:
        _r = run_experiment(specs["gbm_rolling4y"], paths, source=source, research=research)
        _built = sum(b.status != "reused" for b in _r.builds)
        run_done.append(_r.run_id)
        _out = mo.md(f"run **{_r.run_id}** · built {_built}, reused {len(_r.builds) - _built} · "
                     f"n_trials {_r.stats.get('n_trials', float('nan')):.0f}")
    _out
    return (run_done,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 4. Recorded runs

    The latest finished run of each experiment.
    """)
    return


@app.cell
def _(Registry, group_trials, load_run, mo, paths, run_done, specs):
    _ = run_done
    _runs = Registry(paths.experiments_db).runs()
    _done = _runs.filter(_runs["status"] == "done")
    latest = {}
    for _k, _s in specs.items():
        _ids = _done.filter(_done["experiment"] == _s.name)["run_id"].to_list()
        if _ids:
            latest[_k] = load_run(paths, _ids[-1])
    _trials = group_trials(paths)
    mo.vstack([
        mo.ui.table(_runs.drop("symbols", "strategy_id"), selection=None),
        mo.md(f"trials in the group: **{_trials.height}** "
              f"({_trials['trades_hash'].n_unique() if _trials.height else 0} distinct trade sets)  \n"
              + ("using " + ", ".join(f"`{k}` {v.run_id}" for k, v in latest.items()) if latest else
                 "**no finished runs yet**")),
    ])
    return (latest,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 5. By test year

    Training rows, trades, net bp per trade and AUC for the two GBMs, with the control's net for
    reference.
    """)
    return


@app.cell
def _(latest, mo, pl, plots):
    mo.stop(len(latest) < 3, mo.md("_needs a finished run of all three experiments_"))
    _cols = ["n_train", "n_trades", "net_bp", "clf_auc"]

    def _summ(k, cols):
        s = latest[k].summary()
        return s.select("label", *[pl.col(c).alias(f"{k}.{c}") for c in cols if c in s.columns])

    by_year = (_summ("take_all", ["net_bp"]).join(_summ("gbm", _cols), on="label", how="left")
               .join(_summ("gbm_rolling4y", _cols), on="label", how="left"))
    overall = {k: v.summary().filter(pl.col("label") == "all").row(0, named=True) for k, v in latest.items()}
    run_stats = {k: dict(v.metrics.filter(pl.col("fold").is_null()).select("name", "value").rows())
                 for k, v in latest.items()}
    _two = {"gbm (expanding)": latest["gbm"], "gbm (rolling 4y)": latest["gbm_rolling4y"]}
    mo.vstack([mo.ui.table(by_year, selection=None), plots.fold_bars(_two, "net_bp"),
               plots.fold_bars(_two, "clf_auc"), plots.cumulative_pnl(latest)])
    return overall, run_stats


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 6. Kept vs dropped

    For each GBM, the events it kept and the events it dropped in each test year, scored with the
    control's per-event net (every cost included). **kept − dropped** is how much better the
    model's choice is than what it threw away. The 2016 check: if both schemes train the 2016 fold
    on the same rows (section 2), the two GBMs must keep exactly the same 2016 events.
    """)
    return


@app.cell
def _(latest, mo, pl):
    mo.stop(len(latest) < 3 or any(v.predictions is None for v in latest.values()))
    _base = latest["take_all"].predictions.select("event_id", "fold_label", pl.col("net").alias("would_net"))

    def kept_dropped(k):
        p = _base.join(latest[k].predictions.select("event_id", (pl.col("size") > 0).alias("kept")),
                       on="event_id", how="inner")
        g = (p.group_by("fold_label").agg(
                pl.col("kept").sum().alias("kept"), (~pl.col("kept")).sum().alias("dropped"),
                (pl.col("would_net").filter("kept").mean() * 1e4).alias("net_kept"),
                (pl.col("would_net").filter(~pl.col("kept")).mean() * 1e4).alias("net_dropped"))
             .with_columns((pl.col("net_kept") - pl.col("net_dropped")).alias("kept_minus_dropped"))
             .sort("fold_label"))
        return p, g

    kd = {k: kept_dropped(k) for k in ("gbm", "gbm_rolling4y")}
    kd_table = (kd["gbm"][1].select("fold_label", *[pl.col(c).alias(f"expanding.{c}") for c in kd["gbm"][1].columns[1:]])
                .join(kd["gbm_rolling4y"][1].select("fold_label", *[pl.col(c).alias(f"rolling.{c}")
                                                                   for c in kd["gbm_rolling4y"][1].columns[1:]]),
                      on="fold_label", how="full", coalesce=True).sort("fold_label"))
    _k16 = {k: set(kd[k][0].filter((pl.col("fold_label") == "2016") & pl.col("kept"))["event_id"]) for k in kd}
    same_2016 = _k16["gbm"] == _k16["gbm_rolling4y"]
    mo.vstack([mo.ui.table(kd_table.with_columns(pl.selectors.float().round(2)), selection=None),
               mo.md(f"2016: the two GBMs keep **{'the same' if same_2016 else 'different'}** events "
                     f"({len(_k16['gbm']):,} vs {len(_k16['gbm_rolling4y']):,})")])
    return kd, kd_table, same_2016


@app.cell
def _(EARLY, LATE, go, kd_table, mo, pl):
    _fig = go.Figure()
    for _name, _col, _color in (("expanding", "expanding.kept_minus_dropped", "#1d3557"),
                                ("rolling 4y", "rolling.kept_minus_dropped", "#e76f51")):
        _fig.add_trace(go.Bar(x=kd_table["fold_label"], y=kd_table[_col], name=_name, marker_color=_color))
    _fig.add_vrect(x0=-0.5, x1=len(EARLY) - 0.5, fillcolor="#8d99ae", opacity=0.12, line_width=0,
                   annotation_text="inverted (expanding)", annotation_position="top left")
    _fig.update_layout(title="kept − dropped, net bp per event", barmode="group", height=360,
                       template="plotly_white", yaxis_title="bp")

    def _mean(col, years):
        return float(kd_table.filter(pl.col("fold_label").is_in(years))[col].mean())

    gaps = {s: {"early": _mean(f"{s}.kept_minus_dropped", EARLY), "late": _mean(f"{s}.kept_minus_dropped", LATE)}
            for s in ("expanding", "rolling")}
    mo.vstack([_fig, mo.md("mean kept − dropped (bp): " + " · ".join(
        f"{s} early {g['early']:+.2f}, late {g['late']:+.2f}" for s, g in gaps.items()))])
    return (gaps,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 7. Against chance

    Random subsets of the control's events, the same size as the rolling GBM's kept set in each
    test year (as in n01 §8, which found 12.6% for the expanding GBM).
    """)
    return


@app.cell
def _(kd, mo, np, pl):
    _p = kd["gbm_rolling4y"][0]
    _rng = np.random.default_rng(20261128)
    _draws = 2000
    _tot, _n = np.zeros(_draws), 0
    for _, _g in _p.group_by("fold_label", maintain_order=True):
        _x, _k = _g["would_net"].to_numpy(), int(_g["kept"].sum())
        _n += _k
        if _k:
            _tot += _x[np.argsort(_rng.random((_draws, _x.size)), axis=1)[:, :_k]].sum(axis=1)
    _random = _tot / max(_n, 1) * 1e4
    rolling_bp = float(_p.filter("kept")["would_net"].mean() * 1e4)
    rolling_beat = float((_random >= rolling_bp).mean())
    mo.md(f"rolling GBM **{rolling_bp:+.2f} bp**; random subsets mean {_random.mean():+.2f} bp "
          f"(5–95%: {np.percentile(_random, 5):+.2f} to {np.percentile(_random, 95):+.2f}); "
          f"**{rolling_beat:.1%}** do at least as well")
    return (rolling_beat,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 8. Conclusions
    """)
    return


@app.cell
def _(fold_table, gaps, mo, overall, rolling_beat, run_stats, same_2016):
    _e, _r = gaps["expanding"]["late"], gaps["rolling"]["late"]
    _window = _e > 0 and _r < 0.5 * _e
    _same_fold = bool(fold_table.filter(fold_table["test"] == "2016")["same fold"][0])
    _check = ("the 2016 fold is the same in both schemes and the two GBMs keep the same 2016 events, as they must"
              if _same_fold and same_2016 else
              "**the 2016 fold is the same in both schemes but the kept events differ: check before reading on**"
              if _same_fold else
              "the 2016 fold differs between the schemes (the data starts after 2012?), so there is no 2016 check")
    _g, _gr = overall["gbm"], overall["gbm_rolling4y"]
    _rs = run_stats["gbm_rolling4y"]
    mo.md(f"""
    - **Check.** {_check}.
    - **Late years.** Kept − dropped averages {_e:+.2f} bp (expanding) and {_r:+.2f} bp (rolling 4y) in
      2019–2023: by the reading fixed before the run, the late improvement comes from
      **{"the training window" if _window else "the test years"}**{"" if _e > 0 else
      " (but the expanding GBM's late gap isn't positive here, so the question doesn't arise)"}.
    - **Overall.** Rolling GBM {_gr["net_bp"]:+.2f} bp net on {int(_gr["n_trades"]):,} trades, AUC
      {_gr["clf_auc"]:.3f} (expanding: {_g["net_bp"]:+.2f} bp, {int(_g["n_trades"]):,} trades, AUC
      {_g["clf_auc"]:.3f}). PSR {_rs.get("psr", float("nan")):.2f}, DSR {_rs.get("dsr", float("nan")):.2f} with
      n_trials {_rs.get("n_trials", float("nan")):.0f}; {rolling_beat:.0%} of random same-size subsets do as well.
    """)
    return


if __name__ == "__main__":
    app.run()
