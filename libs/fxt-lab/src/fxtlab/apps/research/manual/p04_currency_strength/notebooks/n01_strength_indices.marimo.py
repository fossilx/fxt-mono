import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="manual/p04_currency_strength")


@app.cell
def _():
    import marimo as mo
    import numpy as np
    import plotly.graph_objects as go
    import polars as pl

    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import choices
    from fxtlab.apps.research.manual.common import GROUP
    from fxtlab.apps.research.manual.common.strength import (
        DXY_WEIGHTS, StrengthConfig, build, built_years, contributions, levels, load_closes,
        load_strength, pair_returns, pairs_for, rebase, trend_z, weighted_returns,
    )
    from fxtlab.apps.research.manual.p04_currency_strength import PROJECT
    return (DXY_WEIGHTS, GROUP, PROJECT, StrengthConfig, build, built_years, choices, contributions, get_lake, go,
            levels, load_closes, load_strength, mo, np, pair_returns, pairs_for, pl, rebase, trend_z,
            weighted_returns)


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: currency strength indices

    One index per currency, built from **all** major pairs. Per bar, pair returns are split
    into currency moves by least squares: `r_XY = s_X − s_Y`, with the strengths summing to zero.
    On a full set of pairs that is simply each currency against an equal-weighted basket
    (`others`: the other seven currencies; `all`: all eight, itself included).

    The indices are built once per config and stored in the group's data
    (`runs/manual/common/data/strength/`), so other projects can use them too.
    """)
    return


@app.cell
def _(GROUP, get_lake):
    lake = get_lake()
    out = GROUP.common().ensure().partitioned("strength")
    return lake, out


@app.cell
def _(choices, lake, mo):
    _opts = choices(lake, "interval", "derived", source="dukascopy", market="forex", symbol="EURUSD")
    interval = mo.ui.dropdown(options=_opts, value="1HOUR" if "1HOUR" in _opts else (_opts[0] if _opts else None),
                              label="bar interval")
    basket = mo.ui.dropdown(options=["others", "all"], value="others", label="basket")
    return basket, interval


@app.cell
def _(choices, interval, lake, mo):
    _opts = [str(y) for y in choices(lake, "year", "derived", source="dukascopy", market="forex",
                                     symbol="EURUSD", interval=interval.value)] if interval.value else []
    years = mo.ui.multiselect(options=_opts, value=_opts[-2:], label="year(s)")
    return (years,)


@app.cell
def _(mo):
    build_btn = mo.ui.run_button(label="build missing years")
    return (build_btn,)


@app.cell
def _(basket, build_btn, interval, mo, years):
    mo.vstack([
        mo.md("### Data"),
        mo.hstack([interval, basket, years, build_btn], justify="start", gap=2),
    ])
    return


@app.cell
def _(StrengthConfig, basket, build, build_btn, built_years, interval, lake, mo, out, years):
    mo.stop(not (interval.value and years.value), mo.md("_Pick an interval and year(s)._"))
    cfg = StrengthConfig(interval=interval.value, basket=basket.value)
    _want = sorted(int(y) for y in years.value)
    if build_btn.value:
        with mo.status.spinner(title=f"building {cfg.interval} strength for {_want}..."):
            build(lake, out, cfg, _want)
    _have = built_years(out, cfg)
    _missing = [y for y in _want if y not in _have]
    mo.stop(bool(_missing), mo.md(f"_Config `{cfg.hash}`: years {_missing} aren't built yet. "
                                  "Press **build missing years** (or use the CLI for many years / 1MIN)._"))
    mo.md(f"Config `{cfg.hash}` · {cfg.interval} · basket `{cfg.basket}` · built years {_have}")
    return (cfg,)


@app.cell
def _(cfg, lake, load_closes, load_strength, out, pair_returns, years):
    _yrs = sorted(int(y) for y in years.value)
    rets = load_strength(out, cfg, _yrs)
    # pair returns on exactly the strength rows, so window slices line up
    prets = rets.select("time").join(pair_returns(load_closes(lake, cfg, _yrs)), on="time", how="left")
    ccy = list(cfg.currencies)
    return ccy, prets, rets


@app.cell
def _(mo, rets):
    win = mo.ui.slider(24, max(48, min(rets.height, 24 * 260)), step=24, value=min(rets.height, 24 * 20),
                       label="window (bars)", show_value=True)
    back = mo.ui.slider(0, max(rets.height - 24, 0), step=24, value=0, label="window ends N bars before the last",
                        show_value=True)
    mo.hstack([win, back], justify="start", gap=2)
    return back, win


@app.cell
def _(back, prets, rets, win):
    _end = rets.height - back.value
    _start = max(0, _end - win.value)
    w_rets = rets.slice(_start, _end - _start)
    w_prets = prets.slice(_start, _end - _start)
    return w_prets, w_rets


@app.cell
def _(ccy, go, levels, rebase, w_rets):
    _lvl = rebase(levels(w_rets, ccy))
    _fig = go.Figure()
    for _c in ccy:
        _fig.add_trace(go.Scatter(x=_lvl["time"], y=_lvl[_c], mode="lines", name=_c))
    _fig.update_layout(template="plotly_white", height=480, hovermode="x unified",
                       margin={"l": 60, "r": 20, "t": 50, "b": 30},
                       title="Strength indices, rebased to 100 at the window start")
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## USD: equal-weighted vs DXY-style weights

    The ICE dollar index is a weighted geometric index: log change = Σ w·r(USD vs counter) with
    EUR 57.6%, JPY 13.6%, GBP 11.9%, CAD 9.1%, SEK 4.2%, CHF 3.6%. SEK isn't among the 28 pairs,
    so the proxy drops it and scales the other weights up (÷ 0.958). It is close to "USD vs EUR",
    while the equal-weighted index spreads the move over all seven counters.
    """)
    return


@app.cell
def _(DXY_WEIGHTS, go, levels, pl, rebase, w_prets, w_rets, weighted_returns):
    _w = weighted_returns(w_prets, "USD", DXY_WEIGHTS)
    _lvl = rebase(levels(w_rets.select("time", "USD").join(_w, on="time"), ["USD", "USD_w"]))
    _corr = w_rets.select("USD").with_columns(_w["USD_w"]).select(pl.corr("USD", "USD_w")).item()
    _fig = go.Figure()
    _fig.add_trace(go.Scatter(x=_lvl["time"], y=_lvl["USD"], mode="lines", name="USD (equal weight)"))
    _fig.add_trace(go.Scatter(x=_lvl["time"], y=_lvl["USD_w"], mode="lines", name="DXY proxy (no SEK)"))
    _fig.update_layout(template="plotly_white", height=360, hovermode="x unified",
                       margin={"l": 60, "r": 20, "t": 50, "b": 30},
                       title=f"USD indices over the window · bar-return correlation {_corr:.2f}")
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Who is driving a currency's move?

    Over the window, the target's move against each counter currency (sum of pair log returns,
    in bp, positive = the target gained). A move against all seven is the target's own; a move
    against one or two is mostly those counters.
    """)
    return


@app.cell
def _(ccy, mo):
    target = mo.ui.dropdown(options=ccy, value="USD", label="target currency")
    target
    return (target,)


@app.cell
def _(ccy, contributions, go, target, w_prets):
    contrib = contributions(w_prets, target.value, ccy)
    _fig = go.Figure(go.Bar(x=contrib["counter"], y=contrib["move_bp"], text=contrib["pair"],
                            marker_color=["#2ca02c" if v > 0 else "#d62728" for v in contrib["move_bp"]]))
    _fig.update_layout(template="plotly_white", height=320, margin={"l": 60, "r": 20, "t": 50, "b": 30},
                       title=f"{target.value} vs each counter over the window (bp)", yaxis_title="bp")
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Snapshot at the window's last bar

    Trend z per currency: the index change over `horizon` bars divided by its own volatility × √horizon
    (causal). For every pair: the strength spread `z(base) − z(quote)` next to the pair's own z over the
    same horizon. **aligned** = the spread is beyond the threshold and the pair moved the same way:
    the "strong currency vs weak currency, and the pair confirms" setup. A description of the bar, not
    a tested signal.
    """)
    return


@app.cell
def _(mo):
    horizon = mo.ui.slider(4, 240, step=4, value=24, label="horizon (bars)", show_value=True)
    thr = mo.ui.slider(0.5, 4.0, step=0.25, value=1.5, label="spread threshold (z)", show_value=True)
    mo.hstack([horizon, thr], justify="start", gap=2)
    return horizon, thr


@app.cell
def _(ccy, horizon, mo, pairs_for, pl, prets, rets, thr, trend_z, w_rets):
    _t = w_rets["time"][-1]
    _zc = trend_z(rets, ccy, horizon.value).filter(pl.col("time") == _t).row(0, named=True)
    _pairs = pairs_for(ccy, prets.columns)
    _zp = trend_z(prets, _pairs, horizon.value).filter(pl.col("time") == _t).row(0, named=True)
    _rank = pl.DataFrame({"currency": ccy, "trend_z": [_zc[c] for c in ccy]}).sort("trend_z", descending=True)
    snap = pl.DataFrame({
        "pair": _pairs,
        "spread_z": [(_zc[p[:3]] or 0.0) - (_zc[p[3:]] or 0.0) for p in _pairs],
        "pair_z": [_zp[p] for p in _pairs],
    }).with_columns(
        ((pl.col("spread_z").abs() >= thr.value) & (pl.col("spread_z").sign() == pl.col("pair_z").sign()))
        .alias("aligned")
    ).sort(pl.col("spread_z").abs(), descending=True)
    mo.vstack([
        mo.md(f"**{_t}**"),
        mo.hstack([mo.vstack([mo.md("Currencies by trend z"), _rank]),
                   mo.vstack([mo.md("Pairs by |strength spread|"), mo.ui.table(snap, page_size=10)])],
                  justify="start", gap=2, align="start"),
    ])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Data check

    `fit_rms_bp`: how far the pairs are from `r_XY = s_X − s_Y` on each bar. Cross rates of the same
    feed should be nearly consistent, so large values point at stale or bad bars (or a pair that was
    carried forward). `pairs`: how many of the 28 pairs had a return.
    """)
    return


@app.cell
def _(pl, rets):
    rets.select(
        pl.len().alias("bars"),
        pl.col("pairs").min().alias("min_pairs"),
        (pl.col("pairs") < 28).mean().round(4).alias("share_bars_missing_pairs"),
        pl.col("fit_rms_bp").median().round(3).alias("fit_rms_median_bp"),
        pl.col("fit_rms_bp").quantile(0.99).round(3).alias("fit_rms_p99_bp"),
        pl.col("fit_rms_bp").max().round(3).alias("fit_rms_max_bp"),
    )
    return


if __name__ == "__main__":
    app.run()
