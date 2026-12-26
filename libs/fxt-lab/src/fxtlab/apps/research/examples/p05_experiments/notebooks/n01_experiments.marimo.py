import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="examples/p05_experiments")


@app.cell
def _():
    import marimo as mo
    import polars as pl

    from fxtlab.research import plots
    from fxtlab.research.core import Research
    from fxtlab.research.pipeline import ExperimentSpec, load_run, plan, run_experiment
    from fxtlab.research.registry import LockboxLedger, Registry, group_trials
    from fxtlab.research.sources import LakeSource
    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.p05_experiments import EXPERIMENTS, PROJECT
    return (
        EXPERIMENTS,
        ExperimentSpec,
        LakeSource,
        LockboxLedger,
        PROJECT,
        Registry,
        Research,
        get_lake,
        group_trials,
        load_run,
        mo,
        pl,
        plan,
        plots,
        run_experiment,
    )


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: declared experiments

    An **experiment** is a TOML file naming the data and the component (with settings) for every
    role: sampler, labeler, weighting, features, cv, model, sizer, backtest. Running it:

    1. builds whatever isn't built yet into the **group's** research root (shared by every project in
       the group, so a second experiment on the same events reuses them);
    2. evaluates (purged walk-forward, after costs);
    3. **records the run** in this project's `experiments.db`: every config by role, the artifacts
       read, every metric, and the trial count and deflated Sharpe across the whole group.

    Each run is a trial. Runs whose trades are identical count once; `purpose = "control"`
    (a baseline) doesn't count. The lockbox year is only reachable from the CLI (`--lockbox`), once
    per strategy, ever.
    """)
    return


@app.cell
def _(EXPERIMENTS, mo):
    _files = sorted(p.name for p in EXPERIMENTS.glob("*.toml"))
    spec_pick = mo.ui.dropdown(options=_files, value=_files[0], label="experiment")
    spec_pick
    return (spec_pick,)


@app.cell
def _(EXPERIMENTS, ExperimentSpec, mo, pl, spec_pick):
    spec_path = EXPERIMENTS / spec_pick.value
    spec = ExperimentSpec.from_toml(spec_path)
    _cfg = pl.DataFrame([{"role": r, "component": c.typeid(), "config hash": c.config_hash(),
                          "settings": ", ".join(f"{k}={v}" for k, v in c.payload().items())}
                         for r, c in spec.configs().items()])
    mo.vstack([
        mo.md(f"**{spec.name}** · {spec.purpose} · strategy `{spec.strategy_id}` · spec `{spec.spec_hash()}`  \n"
              f"{spec.description}"),
        mo.accordion({"spec file": mo.md(f"```toml\n{spec_path.read_text()}\n```")}),
        mo.ui.table(_cfg, selection=None),
    ])
    return (spec,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Plan

    Each stage's artifact key for each symbol, and whether it's already built. Nothing runs here.
    """)
    return


@app.cell
def _(LakeSource, PROJECT, Research, get_lake, mo, plan, spec):
    paths = PROJECT.paths()
    source = LakeSource(get_lake())
    research = Research(paths.research)
    the_plan = plan(spec, research, source)
    mo.vstack([
        mo.md(f"research root (group-wide): `{paths.research}`  \nregistry: `{paths.experiments_db}`"),
        mo.ui.table(the_plan.table(), selection=None),
        mo.md(f"**{len(the_plan.missing())}** of {len(the_plan.steps)} artifacts to build"),
    ])
    return paths, research, source


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Run

    Records a trial (unless the spec is a control). Building can take a while the first time;
    afterwards the artifacts are reused.
    """)
    return


@app.cell
def _(mo):
    run_button = mo.ui.run_button(label="run the experiment (records a run)")
    run_button
    return (run_button,)


@app.cell
def _(mo, paths, research, run_button, run_experiment, source, spec):
    mo.stop(not run_button.value, mo.md("_not run yet_"))
    result = run_experiment(spec, paths, source=source, research=research)
    _built = sum(b.status != "reused" for b in result.builds)
    mo.vstack([
        mo.md(f"run **{result.run_id}** · built {_built}, reused {len(result.builds) - _built} · "
              + " · ".join(f"{k} {v:.3g}" for k, v in result.stats.items())),
        mo.ui.table(result.evaluation.summary(), selection=None),
    ])
    return (result,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Recorded runs

    Everything recorded in this project, and the trials across the group.
    """)
    return


@app.cell
def _(LockboxLedger, Registry, group_trials, mo, paths, run_button):
    _ = run_button.value                                # refresh after a run
    runs = Registry(paths.experiments_db).runs()
    _trials = group_trials(paths)
    mo.vstack([
        mo.ui.table(runs.drop("symbols"), selection=None),
        mo.md(f"trials in the group: **{_trials.height}** "
              f"({_trials['trades_hash'].n_unique() if _trials.height else 0} distinct trade sets) · "
              f"lockbox looks (all projects): {LockboxLedger(paths.lockbox_db).looks().height}"),
    ])
    return (runs,)


@app.cell
def _(mo, runs):
    _ids = runs.filter(runs["status"] == "done")["run_id"].to_list()
    mo.stop(not _ids, mo.md("_no finished runs yet_"))
    picks = mo.ui.multiselect(options=_ids, value=_ids[-2:], label="compare runs")
    picks
    return (picks,)


@app.cell
def _(load_run, mo, paths, picks, plots, runs):
    mo.stop(not picks.value)
    loaded = {}
    for _rid in picks.value:
        _name = runs.filter(runs["run_id"] == _rid)["experiment"][0]
        loaded[f"{_name} · {_rid[-6:]}"] = load_run(paths, _rid)
    mo.vstack([plots.cumulative_pnl(loaded), plots.fold_bars(loaded, "net_bp"),
               mo.accordion({k: mo.vstack([mo.ui.table(v.summary(), selection=None),
                                           mo.ui.table(v.configs.drop("config_json"), selection=None),
                                           mo.ui.table(v.artifacts, selection=None)])
                             for k, v in loaded.items()})])
    return


if __name__ == "__main__":
    app.run()
