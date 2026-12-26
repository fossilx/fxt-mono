import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="pooled_pairs_process/eurjpy_rerun")


@app.cell
def _():
    import marimo as mo
    import numpy as np
    import plotly.graph_objects as go
    import polars as pl

    from fxtlab.research import plots
    from fxtlab.research.core import Research
    from fxtlab.research.pipeline import ExperimentSpec, load_run, plan, run_experiment
    from fxtlab.research.registry import LockboxLedger, Registry, group_trials
    from fxtlab.research.sources import LakeSource
    from fxtlake.services import get_lake
    from fxtlab.apps.research.pooled_pairs_process.eurjpy_rerun import EXPERIMENTS, PROJECT
    return (
        EXPERIMENTS,
        ExperimentSpec,
        LakeSource,
        LockboxLedger,
        PROJECT,
        Registry,
        Research,
        get_lake,
        go,
        group_trials,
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
    #: the earlier run (ML pipeline spec v3 §9.5), overall test years 2016–2023
    EARLIER = {
        "take_all": {"n_trades": 4739, "gross_bp": 0.72, "cost_bp": 0.96, "net_bp": -0.24, "positive_years": 3},
        "gbm": {"net_bp": 0.94},
    }
    #: the spec files, in the order they're run
    SPECS = {"take_all": "take_all.toml", "gbm": "gbm.toml"}
    return EARLIER, SPECS


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: the EURJPY baseline, rerun

    The earlier baseline, rerun on `fxtlab.research`:
    CUSUM events (h = 3) traded in the direction of the move (**follow**), labelled with a
    triple barrier (k = 1, 48-hour vertical), 16 baseline bar features, purged walk-forward with
    test years **2016–2023** and **2024 held back** as the lockbox.

    Two experiments, run in this order:

    | | spec | purpose | model → sizer | question |
    |---|---|---|---|---|
    | 1 | `take_all.toml` | control | take every event | is there an edge before any model? |
    | 2 | `gbm.toml` | trial | GBM meta-model → trade above the prior | can a model pick the better events? |

    The control builds everything; the trial reuses it. This notebook walks through the same
    steps as the CLI (each section names its command), reads the runs already recorded, and only
    runs an experiment when you press its button.
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 1. The two specs

    `pixi run research list` shows the project; the specs live in its `experiments/` folder.
    The rows marked **differs** are the only differences: every stage that builds data is identical,
    which is why the trial can reuse the control's artifacts.
    """)
    return


@app.cell
def _(EXPERIMENTS, ExperimentSpec, SPECS, mo, pl):
    specs = {k: ExperimentSpec.from_toml(EXPERIMENTS / f) for k, f in SPECS.items()}

    def _settings(c):
        return ", ".join(f"{k}={v}" for k, v in c.payload().items())

    _a, _b = (s.configs() for s in specs.values())
    spec_diff = pl.DataFrame([
        {"role": r, "take_all": f"{_a[r].typeid()}  ({_settings(_a[r])})",
         "gbm": f"{_b[r].typeid()}  ({_settings(_b[r])})",
         "": "differs" if _a[r].config_hash() != _b[r].config_hash() else ""}
        for r in _a
    ])
    mo.vstack([
        mo.md("  \n".join(f"**{s.name}** · {s.purpose} · strategy `{s.strategy_id}` · spec `{s.spec_hash()}`"
                          for s in specs.values())),
        mo.ui.table(spec_diff, selection=None),
        mo.accordion({f"{SPECS[k]}": mo.md(f"```toml\n{(EXPERIMENTS / SPECS[k]).read_text()}\n```")
                      for k in specs}),
    ])
    return (specs,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 2. Plan

    `pixi run research experiment plan <spec> --project pooled_pairs_process/eurjpy_rerun`

    The artifact key of every stage, and whether it's already built. Nothing runs here.
    Keys depend on the settings and the data *format*, never on how many years are in the lake,
    so they should match these on any machine:
    events `adb8c807c47c`, labels `424aece501aa`, weights `6e5697ff80cf`, features `04cfd0fc0f45`.
    Before the first run, the control's plan shows 4 of 4 to build; afterwards both show 0 of 4.
    """)
    return


@app.cell
def _(LakeSource, PROJECT, Research, get_lake):
    paths = PROJECT.paths()
    source = LakeSource(get_lake())
    research = Research(paths.research)
    return paths, research, source


@app.cell
def _(mo, paths, plan, research, run_done, source, specs):
    _ = run_done  # re-plan after a run
    plans = {k: plan(s, research, source) for k, s in specs.items()}
    _shared = {k: p.table().select("role", "artifact_key").rows() for k, p in plans.items()}
    _same = _shared["take_all"] == _shared["gbm"]
    mo.vstack([
        mo.md(f"research root (shared by the group): `{paths.research}`  \n"
              f"project registry: `{paths.experiments_db}`"),
        mo.ui.table(plans["take_all"].table().drop("upstream"), selection=None),
        mo.md("  \n".join(f"`{k}`: **{len(p.missing())}** of {len(p.steps)} artifacts to build"
                          for k, p in plans.items())
              + f"  \nsame artifact keys in both plans: **{_same}**"),
    ])
    return (plans,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 3. Run

    `pixi run research experiment run <spec> --project pooled_pairs_process/eurjpy_rerun`

    Each press records a new run in this project's `experiments.db`. The control doesn't count as
    a trial; a trial whose trades are identical to an earlier one counts once. Never `--lockbox`
    here: that spends the single look at 2024 for this strategy. The first control run does the
    slow part (the one-minute barrier scan); the trial reuses everything.
    """)
    return


@app.cell
def _(mo):
    run_all_button = mo.ui.run_button(label="run take_all, then gbm (records two runs)")
    run_all_button
    return (run_all_button,)


@app.cell
def _(mo, paths, research, run_all_button, run_experiment, source, specs):
    # no mo.stop here: the cells below wait on `run_done`, and must still run when nothing was run
    run_done = []
    _out = [mo.md("_not run from here; the sections below read the recorded runs_")]
    if run_all_button.value:
        _out = []
        for _k, _s in specs.items():
            _r = run_experiment(_s, paths, source=source, research=research)
            _built = sum(b.status != "reused" for b in _r.builds)
            run_done.append(_r.run_id)
            _out.append(mo.md(f"`{_k}`: run **{_r.run_id}** · built {_built}, reused {len(_r.builds) - _built}"))
    mo.vstack(_out)
    return (run_done,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 4. Files created

    Under the group's research root, one folder per artifact key: a file per year for the
    events, labels and features; one file for the weights (uniqueness needs every year at once)
    and for the private cache of barrier touches. The project keeps only its registry and each
    run's predictions. No `runs/lockbox.db` until a lockbox run.
    """)
    return


@app.cell
def _(mo, paths, pl, plans, run_done):
    _ = run_done
    _root = paths.research
    _rows = []
    for _s in plans["take_all"].steps:
        _kind = _s.config.typeid().split("/")[0]
        _files = sorted((_root / _kind / f"key={_s.key}").rglob("*.parquet"))
        _years = sorted({p.parent.name.removeprefix("year=") for p in _files if p.parent.name.startswith("year=")})
        _rows.append({"role": _s.role, "folder": f"{_kind}/key={_s.key}", "files": len(_files),
                      "years": f"{_years[0]}–{_years[-1]}" if _years else "(one file)",
                      "MB": round(sum(p.stat().st_size for p in _files) / 1e6, 2)})
    for _p in sorted(_root.glob("*/_cache/*/key=*")):
        _files = list(_p.rglob("*.parquet"))
        _rows.append({"role": "cache", "folder": str(_p.relative_to(_root)), "files": len(_files),
                      "years": "(one file)", "MB": round(sum(f.stat().st_size for f in _files) / 1e6, 2)})
    _proj = sorted(str(p.relative_to(paths.root)) for p in paths.root.rglob("*") if p.is_file())
    mo.vstack([
        mo.ui.table(pl.DataFrame(_rows), selection=None),
        mo.md(f"project folder `{paths.root}`:\n\n```\n" + "\n".join(_proj) + "\n```  \n"
              f"`runs/lockbox.db` exists: **{paths.lockbox_db.exists()}**"),
    ])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 5. Recorded runs

    `pixi run research experiment runs --project pooled_pairs_process/eurjpy_rerun`

    The sections below use the **latest finished run of each experiment**.
    """)
    return


@app.cell
def _(LockboxLedger, Registry, group_trials, load_run, mo, paths, run_done, specs):
    _ = run_done
    runs = Registry(paths.experiments_db).runs()
    _done = runs.filter(runs["status"] == "done")
    latest = {}
    for _k, _s in specs.items():
        _ids = _done.filter(_done["experiment"] == _s.name)["run_id"].to_list()
        if _ids:
            latest[_k] = load_run(paths, _ids[-1])
    _trials = group_trials(paths)
    mo.vstack([
        mo.ui.table(runs.drop("symbols", "strategy_id"), selection=None),
        mo.md(f"trials in the group: **{_trials.height}** "
              f"({_trials['trades_hash'].n_unique() if _trials.height else 0} distinct trade sets) · "
              # opening the ledger creates the file, so only read it if a lockbox run made it
              f"lockbox looks: {LockboxLedger(paths.lockbox_db).looks().height if paths.lockbox_db.exists() else 0}  \n"
              + ("using " + ", ".join(f"`{k}` {v.run_id}" for k, v in latest.items()) if latest else
                 "**no finished runs yet**: press the run button above, or run the CLI commands")),
    ])
    return (latest,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 6. Results by test year

    Per-trade averages in basis points, after half-spread costs on entry and exit.
    """)
    return


@app.cell
def _(latest, mo, pl):
    mo.stop(len(latest) < 2, mo.md("_needs a finished run of both experiments_"))
    _cols = ["n_trades", "gross_bp", "cost_bp", "net_bp", "sharpe_ann", "clf_auc"]

    def _summ(k):
        s = latest[k].summary()
        return s.select("label", *[pl.col(c).alias(f"{k}.{c}") for c in _cols if c in s.columns])

    by_year = _summ("take_all").join(_summ("gbm"), on="label", how="left")
    overall = {k: latest[k].summary().filter(pl.col("label") == "all").row(0, named=True) for k in latest}
    run_stats = {k: dict(latest[k].metrics.filter(pl.col("fold").is_null()).select("name", "value").rows())
                 for k in latest}
    mo.ui.table(by_year, selection=None)
    return overall, run_stats


@app.cell
def _(latest, mo, plots):
    mo.stop(len(latest) < 2)
    mo.vstack([plots.fold_bars(latest, "net_bp"), plots.cumulative_pnl(latest)])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 7. Against the earlier run

    The new system differs from the old code in ways that move the numbers a little:
    CUSUM resets at data gaps; the minute barrier scan checks minute coverage and breaks
    same-minute ties by ticks; the baseline feature group has 16 bar features (the old trend and
    flow features aren't ported yet); the GBM has no Platt calibration; and walk-forward purges
    and embargoes on the business clock. A trade count close to the earlier one says the events
    and labels match; only then is comparing P&L meaningful.
    """)
    return


@app.cell
def _(EARLIER, latest, mo, overall, pl):
    mo.stop(len(latest) < 2)
    _pos = (latest["take_all"].summary().filter(pl.col("label") != "all")["net_bp"] > 0).sum()
    _n_years = latest["take_all"].summary().filter(pl.col("label") != "all").height
    _t = overall["take_all"]
    compare = pl.DataFrame([
        {"measure": "control trades", "earlier": EARLIER["take_all"]["n_trades"], "now": _t["n_trades"]},
        {"measure": "control gross bp", "earlier": EARLIER["take_all"]["gross_bp"], "now": _t["gross_bp"]},
        {"measure": "control cost bp", "earlier": EARLIER["take_all"]["cost_bp"], "now": _t["cost_bp"]},
        {"measure": "control net bp", "earlier": EARLIER["take_all"]["net_bp"], "now": _t["net_bp"]},
        {"measure": "control positive years (of 8)", "earlier": EARLIER["take_all"]["positive_years"],
         "now": float(_pos)},
        {"measure": "GBM net bp", "earlier": EARLIER["gbm"]["net_bp"], "now": overall["gbm"]["net_bp"]},
    ], schema_overrides={"earlier": pl.Float64, "now": pl.Float64}).with_columns(
        (pl.col("now") - pl.col("earlier")).round(3).alias("change"), pl.col("now").round(3))
    mo.vstack([mo.ui.table(compare, selection=None),
               mo.md(f"control trade count is **{_t['n_trades'] / EARLIER['take_all']['n_trades'] - 1:+.1%}** "
                     f"from the earlier run; positive test years {_pos} of {_n_years}")])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 8. Is the GBM filter better than chance?

    The GBM keeps a subset of the control's events. A fair question: would **dropping the same
    number of events at random**, in each test year, do as well? This draws random subsets of the
    same size per year from the very same events (the control's per-event results, costs included) and compares their
    average net with the GBM's. It is computed from the saved predictions and records nothing.
    """)
    return


@app.cell
def _(mo):
    n_draws = mo.ui.slider(500, 5000, step=500, value=2000, label="random subsets")
    n_draws
    return (n_draws,)


@app.cell
def _(go, latest, mo, n_draws, np, pl):
    mo.stop(len(latest) < 2 or any(v.predictions is None for v in latest.values()))
    # the control trades every event at unit size, so its `net` is each event's full backtest
    # result (spreads, slippage, commission); the GBM decides which of them to keep
    _p = (latest["take_all"].predictions.select("event_id", "fold_label", pl.col("net").alias("would_net"))
          .join(latest["gbm"].predictions.select("event_id", (pl.col("size") > 0).alias("kept")),
                on="event_id", how="inner"))
    _rng = np.random.default_rng(20261128)
    _draws = n_draws.value
    _tot = np.zeros(_draws)
    _n_kept = 0
    for _, _g in _p.group_by("fold_label", maintain_order=True):
        _x = _g["would_net"].to_numpy()
        _k = int(_g["kept"].sum())
        _n_kept += _k
        if _k:
            _idx = np.argsort(_rng.random((_draws, _x.size)), axis=1)[:, :_k]
            _tot += _x[_idx].sum(axis=1)
    random_bp = _tot / max(_n_kept, 1) * 1e4
    gbm_bp = float(_p.filter("kept")["would_net"].mean() * 1e4)
    beat = float((random_bp >= gbm_bp).mean())
    _kd = (_p.group_by("fold_label", "kept").agg(pl.len().alias("events"),
                                               (pl.col("would_net").mean() * 1e4).round(3).alias("net_bp"))
           .sort("fold_label", "kept"))
    _kd = _kd.pivot(on="kept", index="fold_label", values=["events", "net_bp"])
    _fig = go.Figure(go.Histogram(x=random_bp, nbinsx=60, name="random subsets", marker_color="#9aa5b1"))
    _fig.add_vline(x=gbm_bp, line_color="#c0392b", annotation_text=f"GBM {gbm_bp:+.2f} bp")
    _fig.update_layout(title="net bp per trade: random subsets of the same size vs the GBM",
                       xaxis_title="net bp per trade", yaxis_title="subsets", height=340, showlegend=False)
    mo.vstack([
        _fig,
        mo.md(f"GBM **{gbm_bp:+.2f} bp**; random subsets mean {random_bp.mean():+.2f} bp "
              f"(5–95%: {np.percentile(random_bp, 5):+.2f} to {np.percentile(random_bp, 95):+.2f}); "
              f"**{beat:.1%}** of random subsets do at least as well."),
        mo.accordion({"kept (true) vs dropped (false) events, by year": mo.ui.table(_kd, selection=None)}),
    ])
    return beat, gbm_bp, random_bp


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 9. Conclusions
    """)
    return


@app.cell
def _(EARLIER, beat, latest, mo, overall, pl, run_stats):
    mo.stop(len(latest) < 2)
    _t, _g = overall["take_all"], overall["gbm"]
    _gy = latest["gbm"].summary().filter(pl.col("label") != "all")
    _gpos = _gy.filter(pl.col("net_bp") > 0)["label"].to_list()
    _psr = run_stats["gbm"].get("psr", float("nan"))
    _dsr = run_stats["gbm"].get("dsr", float("nan"))
    _match = abs(_t["n_trades"] / EARLIER["take_all"]["n_trades"] - 1) < 0.05
    mo.md(f"""
    - **Reproduction.** The control has {int(_t["n_trades"]):,} trades against
      {EARLIER["take_all"]["n_trades"]:,} before: {"a close match, so events and labels agree"
      if _match else "**not a close match**: check events and labels before comparing P&L"}.
    - **{"No edge" if _t["net_bp"] <= 0 else "An edge"} without a model.** Taking every event makes
      {_t["gross_bp"]:+.2f} bp gross per trade, and costs of {_t["cost_bp"]:.2f} bp leave
      {_t["net_bp"]:+.2f} bp net.
    - **The GBM.** It keeps {int(_g["n_trades"]):,} trades ({_g["n_trades"] / _t["n_trades"]:.0%}) at
      {_g["net_bp"]:+.2f} bp net (earlier {EARLIER["gbm"]["net_bp"]:+.2f}), AUC {_g["clf_auc"]:.3f};
      positive years: {", ".join(_gpos) or "none"}. PSR {_psr:.2f} and DSR {_dsr:.2f}
      {"are below 0.95: the result isn't distinguishable from zero" if _dsr < 0.95
       else "clear 0.95 for the trials so far"}.
    - **Against chance.** {beat:.0%} of random subsets of the same size match it, so the model
      {"does pick better events than chance" if beat < 0.05 else "has not shown it picks better events than chance"}.
    - **Next.** Port the trend/flow features as a second feature group and the calibration, then rerun the GBM
      as a new trial; the lockbox stays closed until a candidate clears these checks.
    """)
    return


if __name__ == "__main__":
    app.run()
