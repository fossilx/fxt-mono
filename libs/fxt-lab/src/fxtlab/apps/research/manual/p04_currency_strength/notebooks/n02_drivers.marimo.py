import marimo

__generated_with = "0.26.0"
app = marimo.App(width="full", app_title="manual/p04_currency_strength: drivers")


@app.cell
def _():
    from datetime import timedelta

    import marimo as mo
    import plotly.graph_objects as go
    import polars as pl
    from plotly.subplots import make_subplots

    from fxtlake.services import get_lake
    from fxtlab.apps.research.manual.common import GROUP
    from fxtlab.apps.research.manual.common.strength import (
        StrengthConfig, build, built_years, contributions, leg_share, levels, load_closes, load_strength,
        pair_legs, pair_returns, pairs_for,
    )
    from fxtlab.apps.research.manual.p04_currency_strength import PROJECT
    return (GROUP, PROJECT, StrengthConfig, build, built_years, contributions, get_lake, go, leg_share, levels,
            load_closes, load_strength, make_subplots, mo, pair_legs, pair_returns, pairs_for, pl, timedelta)


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: who drives a currency's moves, and how that changes

    Pick a currency, the years to look at (`minTime` … `maxTime`) and a `window`. Slide the window
    through the period: the bar chart shows the currency's move against each counter currency
    inside the window. Below, pick one of its pairs: both currencies' indices, the pair's price,
    and how much of the pair's move came from each side, over the whole period.

    Uses the stored 1HOUR indices (default config); build them with n01 or
    `pixi run research manual p04_currency_strength build`.
    """)
    return


@app.cell
def _(GROUP, StrengthConfig, get_lake):
    lake = get_lake()
    out = GROUP.common().ensure().partitioned("strength")
    cfg = StrengthConfig()                      # 1HOUR, basket "others"
    ccy = list(cfg.currencies)
    return ccy, cfg, lake, out


@app.cell
def _(mo):
    build_btn = mo.ui.run_button(label="build missing years")
    return (build_btn,)


@app.cell
def _(build, build_btn, built_years, cfg, lake, mo, out):
    if build_btn.value:
        _years = sorted({k.year for k, _p in lake.derived.scan(source="dukascopy", market="forex",
                                                               interval=cfg.interval)})
        with mo.status.spinner(title=f"building {cfg.interval} strength for {_years}..."):
            build(lake, out, cfg, _years)
    have = built_years(out, cfg)
    mo.stop(not have, mo.vstack([mo.md(f"_No stored indices for config `{cfg.hash}` yet._"), build_btn]))
    return (have,)


@app.cell
def _(ccy, have, mo):
    currency = mo.ui.dropdown(options=ccy, value="USD", label="currency")
    span = mo.ui.range_slider(start=min(have), stop=max(have), step=1,
                              value=[max(min(have), max(have) - 1), max(have)], label="years (minTime … maxTime)",
                              show_value=True)
    win_n = mo.ui.number(start=1, stop=520, step=1, value=4, label="window")
    win_unit = mo.ui.dropdown(options={"days": 1, "weeks": 7, "months (30 d)": 30}, value="weeks", label="unit")
    return currency, span, win_n, win_unit


@app.cell
def _(build_btn, currency, mo, span, win_n, win_unit):
    mo.hstack([currency, span, mo.hstack([win_n, win_unit], gap=0.5), build_btn], justify="start", gap=2)
    return


@app.cell
def _(cfg, lake, load_closes, load_strength, out, pair_returns, span):
    _yrs = list(range(span.value[0], span.value[1] + 1))
    rets = load_strength(out, cfg, _yrs)
    closes = rets.select("time").join(load_closes(lake, cfg, _yrs), on="time", how="left")
    prets = rets.select("time").join(pair_returns(load_closes(lake, cfg, _yrs)), on="time", how="left")
    min_time, max_time = rets["time"].min(), rets["time"].max()
    return closes, max_time, min_time, prets, rets


@app.cell
def _(max_time, min_time, mo, timedelta, win_n, win_unit):
    window = timedelta(days=int(win_n.value) * win_unit.value)
    mo.stop(max_time - min_time <= window,
            mo.md(f"_The window ({window.days} days) is longer than the selected years._"))
    _days = (max_time - min_time - window).days
    start_day = mo.ui.slider(0, _days, step=1, value=_days, label="window start (days after minTime)",
                             full_width=True)
    return start_day, window


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## The window

    Slide to move the window (shaded on the overview) between `minTime` and `maxTime`.
    """)
    return


@app.cell
def _(min_time, start_day, timedelta, window):
    w0 = min_time + timedelta(days=start_day.value)
    w1 = w0 + window
    return w0, w1


@app.cell
def _(currency, go, levels, mo, rets, start_day, w0, w1):
    _lvl = levels(rets, [currency.value])
    _fig = go.Figure(go.Scattergl(x=_lvl["time"], y=_lvl[currency.value], mode="lines", name=currency.value,
                                  line={"width": 1}))
    _fig.add_vrect(x0=w0, x1=w1, fillcolor="#1f77b4", opacity=0.15, line_width=0)
    _fig.update_layout(template="plotly_white", height=200, margin={"l": 60, "r": 20, "t": 30, "b": 20},
                       title=f"{currency.value} index (overview) · window {w0:%Y-%m-%d} → {w1:%Y-%m-%d}",
                       showlegend=False)
    mo.vstack([start_day, _fig])
    return


@app.cell
def _(ccy, contributions, currency, go, pl, prets, w0, w1):
    _w = prets.filter((pl.col("time") >= w0) & (pl.col("time") < w1))
    contrib = contributions(_w, currency.value, ccy)
    _fig = go.Figure(go.Bar(
        x=contrib["counter"], y=contrib["move_bp"],
        text=[f"{p}<br>{s:+.0%}" for p, s in zip(contrib["pair"], contrib["share"])], textposition="outside",
        marker_color=["#2ca02c" if v > 0 else "#d62728" for v in contrib["move_bp"]],
    ))
    _fig.update_layout(template="plotly_white", height=340, margin={"l": 60, "r": 20, "t": 50, "b": 30},
                       yaxis_title="bp",
                       title=f"{currency.value} vs each counter in the window "
                             f"(positive = {currency.value} gained; % = share of all moves)")
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## How the drivers shift over time

    For every day in the period: the share of the currency's move (over the trailing `window`)
    that came from each counter, signed (green = the currency gained against it). Bands that
    change colour or width from month to month are the drivers shifting.
    """)
    return


@app.cell
def _(ccy, currency, go, pl, prets, window):
    _c = currency.value
    _cols = []
    for _y in ccy:
        if _y == _c:
            continue
        if f"{_c}{_y}" in prets.columns:
            _cols.append(pl.col(f"{_c}{_y}").fill_null(0.0).alias(_y))
        elif f"{_y}{_c}" in prets.columns:
            _cols.append((-pl.col(f"{_y}{_c}")).fill_null(0.0).alias(_y))
    _counters = [e.meta.output_name() for e in _cols]
    _roll = (prets.select("time", *_cols)
             .with_columns(pl.col(_counters).rolling_sum_by("time", window_size=f"{window.days}d"))
             .group_by_dynamic("time", every="1d").agg(pl.col(_counters).last()))
    _tot = _roll.select(pl.sum_horizontal(pl.col(_counters).abs())).to_series()
    _share = _roll.select("time", *[(pl.col(y) / _tot).alias(y) for y in _counters])
    _fig = go.Figure(go.Heatmap(
        x=_share["time"], y=_counters, z=[_share[y].to_list() for y in _counters],
        zmin=-0.6, zmax=0.6, colorscale="RdYlGn", colorbar={"title": "share"},
    ))
    _fig.update_layout(template="plotly_white", height=300, margin={"l": 60, "r": 20, "t": 50, "b": 30},
                       title=f"{_c}: signed share of its trailing {window.days}-day move, by counter")
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## One pair, both sides

    A pair's log return splits into the two currencies' strengths: `r = s_base − s_quote` (plus a
    small residual). The bottom panels show the cumulative contribution of each side to the pair's
    move, in pair terms (positive = pushed the pair up: base currency gaining or quote currency losing), and the share of the pair's trailing-`window` move that came from the **other** currency
    (0.5 = equal; near 1 = the other currency is doing the moving).
    """)
    return


@app.cell
def _(ccy, currency, mo, pairs_for, prets):
    _opts = [p for p in pairs_for(ccy, prets.columns) if currency.value in (p[:3], p[3:])]
    pair = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="pair")
    zoom = mo.ui.checkbox(value=False, label="zoom to the window")
    mo.hstack([pair, zoom], justify="start", gap=2)
    return pair, zoom


@app.cell
def _(cfg, closes, currency, go, leg_share, levels, make_subplots, mo, pair, pair_legs, pl, prets, rets, w0, w1,
      window, zoom):
    mo.stop(not pair.value, mo.md("_Pick a pair._"))
    _p = pair.value
    selected = currency.value
    other = _p[3:] if _p[:3] == selected else _p[:3]
    _sel_leg, _oth_leg = ("base_leg", "quote_leg") if _p[:3] == selected else ("quote_leg", "base_leg")

    _lvl = levels(rets, [selected, other])
    legs = pair_legs(rets, prets, _p, cfg)
    _cum = legs.select("time", *[(pl.col(c).fill_null(0.0).cum_sum() * 1e4).alias(c)
                                 for c in ("pair", "base_leg", "quote_leg")])
    _share = leg_share(legs, f"{window.days}d", leg=_oth_leg)

    _fig = make_subplots(rows=5, cols=1, shared_xaxes=True, vertical_spacing=0.025,
                         row_heights=[0.18, 0.18, 0.24, 0.22, 0.18],
                         subplot_titles=[f"{selected} index (selected)", f"{other} index (other)", f"{_p} mid close",
                                         f"{_p} cumulative move by side (bp)",
                                         f"share of {_p}'s trailing {window.days}-day move from {other}"])
    _fig.add_trace(go.Scattergl(x=_lvl["time"], y=_lvl[selected], name=selected, line={"width": 1}), 1, 1)
    _fig.add_trace(go.Scattergl(x=_lvl["time"], y=_lvl[other], name=other, line={"width": 1}), 2, 1)
    _fig.add_trace(go.Scattergl(x=closes["time"], y=closes[_p], name=_p, line={"width": 1, "color": "#444"}), 3, 1)
    _fig.add_trace(go.Scattergl(x=_cum["time"], y=_cum["pair"], name=f"{_p} total",
                                line={"width": 1, "color": "#444"}), 4, 1)
    _fig.add_trace(go.Scattergl(x=_cum["time"], y=_cum[_sel_leg], name=f"from {selected}",
                                line={"width": 1, "color": "#1f77b4"}), 4, 1)
    _fig.add_trace(go.Scattergl(x=_cum["time"], y=_cum[_oth_leg], name=f"from {other}",
                                line={"width": 1, "color": "#ff7f0e"}), 4, 1)
    _fig.add_trace(go.Scattergl(x=_share["time"], y=_share["share"], name=f"{other} share",
                                line={"width": 1, "color": "#ff7f0e"}), 5, 1)
    _fig.add_hline(y=0.5, line_dash="dot", line_color="#888", row=5, col=1)
    _fig.update_yaxes(range=[0, 1], row=5, col=1)
    for _r in range(1, 6):
        _fig.add_vrect(x0=w0, x1=w1, fillcolor="#1f77b4", opacity=0.08, line_width=0, row=_r, col=1)
    _fig.update_layout(template="plotly_white", height=1000, hovermode="x unified",
                       margin={"l": 60, "r": 20, "t": 60, "b": 30},
                       legend={"orientation": "h", "y": 1.04})
    if zoom.value:
        _fig.update_xaxes(range=[w0, w1])
    _fig
    return legs, other, selected


@app.cell
def _(legs, mo, other, pair, pl, selected, w0, w1):
    _w = legs.filter((pl.col("time") >= w0) & (pl.col("time") < w1))
    _sel_leg, _oth_leg = ("base_leg", "quote_leg") if pair.value[:3] == selected else ("quote_leg", "base_leg")
    _s = {c: float(_w[c].fill_null(0.0).sum()) * 1e4 for c in ("pair", _sel_leg, _oth_leg, "resid")}
    mo.md(f"**In the window:** {pair.value} moved {_s['pair']:+.1f} bp = {selected} side {_s[_sel_leg]:+.1f} "
          f"+ {other} side {_s[_oth_leg]:+.1f} + residual {_s['resid']:+.1f} "
          f"(each side in pair terms: positive pushed {pair.value} up)")
    return


if __name__ == "__main__":
    app.run()
