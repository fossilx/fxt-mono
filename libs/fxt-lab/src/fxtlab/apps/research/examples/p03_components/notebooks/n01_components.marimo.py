import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="examples/p03_components")


@app.cell
def _():
    import marimo as mo
    import plotly.graph_objects as go
    import polars as pl

    import fxtlab.research.components  # noqa: F401  (registers every component)
    from fxtlab.research.components.features import BaselineFeatures, features_at, to_wide
    from fxtlab.research.components.labelers import TripleBarrierLabeler
    from fxtlab.research.components.samplers import CusumSampler
    from fxtlab.research.components.side_rules import side_rule_names
    from fxtlab.research.components.weightings import UniquenessWeights
    from fxtlab.research.core import Bars, SymbolKey, components, plan_key, preview
    from fxtlab.research.sources import LakeSource
    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import choices
    from fxtlab.apps.research.examples.p03_components import PROJECT
    return (
        Bars,
        BaselineFeatures,
        CusumSampler,
        LakeSource,
        PROJECT,
        SymbolKey,
        TripleBarrierLabeler,
        UniquenessWeights,
        choices,
        components,
        features_at,
        get_lake,
        go,
        mo,
        pl,
        plan_key,
        preview,
        side_rule_names,
        to_wide,
    )


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: research components

    Every step of the pipeline is a **component**: a config class holding its parameters plus one
    pure function doing the work. Components are grouped by **kind** (sampler, labeler, side rule,
    feature group, weighting, …); each kind has a base class that fixes the table its components
    must produce. Adding a sampler is one file in `fxtlab/research/components/samplers/`, the same
    for every other kind.

    Below: the catalog, then each component run with `preview()`: in memory, through the same
    contract checks as a real build, nothing written.
    """)
    return


@app.cell
def _(components, mo, pl):
    _rows = [
        {"kind": e["kind"], "name": e["name"], "version": e["version"],
         "description": e["description"].split("\n")[0],
         "inputs": ", ".join(r["role"] for r in (e["requires"] or [])),
         "default config hash": e["default_config_hash"]}
        for e in components.catalog()
    ]
    mo.vstack([mo.md("## The catalog"), mo.ui.table(pl.DataFrame(_rows), selection=None)])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Data

    Hourly bars drive the sampler, the barriers, the weights' business clock and the features;
    1MIN bars (if present) are what the triple barrier scans for the first touch.
    """)
    return


@app.cell
def _(choices, get_lake, mo):
    lake = get_lake()
    _opts = choices(lake, "symbol", "derived", source="dukascopy", market="forex", interval="1HOUR")
    mo.stop(not _opts, mo.md("**No 1HOUR bars in the lake.** Build bars first (`fxtlake.apps.derive`)."))
    symbol = mo.ui.dropdown(options=_opts, value=_opts[0], label="symbol", searchable=True)
    symbol
    return lake, symbol


@app.cell
def _(choices, lake, mo, symbol):
    _opts = [str(y) for y in choices(lake, "year", "derived", source="dukascopy", market="forex",
                                     symbol=symbol.value, interval="1HOUR")]
    years = mo.ui.multiselect(options=_opts, value=_opts[-1:], label="year(s)")
    years
    return (years,)


@app.cell
def _(LakeSource, SymbolKey, choices, lake, mo, symbol, years):
    mo.stop(not years.value, mo.md("Pick at least one year."))
    src = LakeSource(lake)
    ds = SymbolKey(source="dukascopy", market="forex", symbol=symbol.value)
    sel_years = tuple(int(y) for y in years.value)
    _m1 = {int(y) for y in choices(lake, "year", "derived", source="dukascopy", market="forex",
                                   symbol=symbol.value, interval="1MIN")}
    has_m1 = set(sel_years) <= _m1
    mo.md(f"`{ds}` · years {', '.join(map(str, sel_years))} · 1MIN bars: "
          f"{'yes' if has_m1 else '**no** (the labeler will scan hourly bars)'}")
    return ds, has_m1, sel_years, src


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 1 · Sampler: `sampler/cusum@1`

    A sampler decides **when** to look: one event per fire. CUSUM accumulates vol-normalised
    returns and fires when a running sum passes ±h. Output: `event_id, symbol, t0, direction, price_t0`
    (+ its extras `ret, z, vol`).
    """)
    return


@app.cell
def _(mo):
    h = mo.ui.slider(1.0, 6.0, step=0.25, value=3.0, label="h", show_value=True)
    h
    return (h,)


@app.cell
def _(CusumSampler, ds, h, mo, preview, sel_years, src):
    sampler = CusumSampler(h=h.value)
    events = preview(sampler, source=src, dataset=ds, years=sel_years)
    mo.vstack([
        mo.md(f"`{sampler.typeid()}` · config hash `{sampler.config_hash()}` · "
              f"**{len(events):,} events**"),
        mo.ui.table(events.frame, page_size=8, selection=None),
    ])
    return events, sampler


@app.cell
def _(Bars, ds, events, pl, sel_years, src):
    # price with the events (bars loaded the same way the components load them)
    from fxtlab.research import plots
    _bars = src.load(Bars("1HOUR", ("mid_close",)), ds).frame
    _bars = _bars.filter(pl.col("time").dt.year().is_in(list(sel_years)))
    plots.price_events(_bars, events.frame, title=f"{ds.symbol} · CUSUM")
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 2 · Labeler: `labeler/triple_barrier@1` + a side rule

    A labeler decides **what happened** after each event. Barriers at ±k·√N·vol around the entry
    and a vertical barrier N bars later; the first touch decides. The **side rule** (`follow` /
    `fade`) turns the sampler's direction into a trade side, so a touch becomes `pt` / `sl` /
    `timeout`. `target` picks what models learn: `meta` (binary), `outcome` (sl/timeout/pt) or
    `return`. Every label has `t1`: the end of its life, which weights and purging rely on.
    """)
    return


@app.cell
def _(mo, side_rule_names):
    k = mo.ui.slider(0.25, 3.0, step=0.25, value=1.0, label="k", show_value=True)
    n_bars = mo.ui.slider(6, 120, step=6, value=48, label="vertical barrier N (bars)", show_value=True)
    rule = mo.ui.dropdown(options=list(side_rule_names()), value="follow", label="side rule")
    target = mo.ui.dropdown(options=["meta", "outcome", "return"], value="meta", label="target")
    mo.hstack([k, n_bars, rule, target])
    return k, n_bars, rule, target


@app.cell
def _(TripleBarrierLabeler, ds, events, has_m1, k, mo, n_bars, pl, preview, rule, sel_years, src,
      target):
    labeler = TripleBarrierLabeler(k=k.value, vertical_bars=n_bars.value, side_rule=rule.value,
                                   target=target.value, scan_interval="1MIN" if has_m1 else None)
    labels = preview(labeler, source=src, dataset=ds, years=sel_years, upstream={"events": events})
    _counts = (labels.frame.group_by("outcome").agg(pl.len().alias("events"),
                                                    (pl.col("ret").mean() * 1e4).alias("mean ret (bp)"))
               .sort("outcome"))
    mo.vstack([
        mo.md(f"`{labeler.typeid()}` · strategy `{labels.frame['strategy_id'][0]}` · "
              f"target kind **{labeler.target_kind()}**"),
        mo.ui.table(_counts, selection=None),
        mo.ui.table(labels.frame, page_size=8, selection=None),
    ])
    return labeler, labels


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 3 · Weighting: `weighting/uniqueness@1`

    Labels overlap in time, so overlapping labels are partly the same observation. Each label's
    **uniqueness** is the average of 1/concurrency over its life, measured on the business clock
    (weekends count as nothing). `weight` = uniqueness × |ret|, `weight_uniq` = uniqueness; both
    have mean 1. Insufficient labels get no weight.
    """)
    return


@app.cell
def _(UniquenessWeights, ds, go, labels, mo, preview, sel_years, src):
    weighting = UniquenessWeights()
    weights = preview(weighting, source=src, dataset=ds, years=sel_years, upstream={"labels": labels})
    _u = weights.frame["uniqueness"].drop_nulls()
    _fig = go.Figure(go.Histogram(x=_u, nbinsx=30))
    _fig.update_layout(height=260, margin={"t": 30, "b": 20}, title="uniqueness",
                       xaxis_title="uniqueness", yaxis_title="labels")
    mo.vstack([
        mo.md(f"mean uniqueness **{_u.mean():.3f}** · mean concurrency "
              f"**{weights.frame['mean_concurrency'].drop_nulls().mean():.2f}** · "
              f"≈ {_u.sum():,.0f} independent samples out of {_u.len():,} labels"),
        _fig,
    ])
    return weighting, weights


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 4 · Feature group: `feature_group/baseline@1`

    Features are per-bar values valid at a bar's close, stored long (one row per bar × name). `to_wide`
    pivots them; `features_at` joins them to the labels at `t0` (backward as-of: never a later bar).
    """)
    return


@app.cell
def _(BaselineFeatures, ds, features_at, labels, mo, preview, sel_years, src, to_wide):
    group = BaselineFeatures()
    _long = preview(group, source=src, dataset=ds, years=sel_years)
    _wide = to_wide(_long.frame, group.specs())
    X = features_at(labels.frame.select("event_id", "symbol", "t0", "side", "target"), _wide)
    mo.vstack([
        mo.md(f"{len(group.names())} features · signed: {', '.join(group.signed_names())}"),
        mo.ui.table(X, page_size=8, selection=None),
    ])
    return (group,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## The same chain, stored

    `build()` stores each table under its **artifact key** = config hash + the keys of its inputs.
    `plan_key` computes them without building anything. Change `h` above: the sampler's config hash
    changes, and so does every key downstream, while the labeler's, weighting's and feature group's
    config hashes stay the same.
    """)
    return


@app.cell
def _(group, labeler, mo, pl, plan_key, sampler, src, weighting):
    _k_ev = plan_key(sampler, src)
    _k_lab = plan_key(labeler, src, {"events": _k_ev})
    _k_w = plan_key(weighting, src, {"labels": _k_lab})
    _k_f = plan_key(group, src)
    _rows = [(c.typeid(), c.config_hash(), k) for c, k in
             ((sampler, _k_ev), (labeler, _k_lab), (weighting, _k_w), (group, _k_f))]
    mo.ui.table(pl.DataFrame(_rows, schema=["component", "config hash", "artifact key"], orient="row"),
                selection=None)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Adding a component

    One file in the kind's folder, plus one import line in that folder's `__init__.py`:

    ```python
    # fxtlab/research/components/samplers/breakout.py
    @component(kind="sampler", name="breakout", version=1)
    class BreakoutSampler(SamplerConfig):
        '''Fires when a bar closes outside the range of the previous `lookback` bars.'''
        lookback: int = Field(24, ge=2, description="range length, bars")

    @BreakoutSampler.implementation
    def detect(inputs, cfg):
        bars = cfg.bars(inputs)                      # declared input, close-time column `t`
        hi = pl.col(cfg.price).shift(1).rolling_max(cfg.lookback)
        lo = pl.col(cfg.price).shift(1).rolling_min(cfg.lookback)
        fired = bars.with_columns(
            pl.when(pl.col(cfg.price) > hi).then(1).when(pl.col(cfg.price) < lo).then(-1)
              .otherwise(0).alias("direction")).filter(pl.col("direction") != 0)
        return events_from_fires(fired.select("t", "direction"), bars, cfg.price)
    ```

    It's then in the catalog, `preview(BreakoutSampler(), ...)` works in this notebook, and every
    labeler, weighting and feature group downstream takes its events unchanged.
    """)
    return


if __name__ == "__main__":
    app.run()
