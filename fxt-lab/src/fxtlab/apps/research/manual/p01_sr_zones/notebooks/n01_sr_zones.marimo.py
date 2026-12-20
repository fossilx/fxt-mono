import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="manual/p01_sr_zones")


@app.cell
def _():
    import marimo as mo
    import numpy as np
    import plotly.graph_objects as go
    import polars as pl

    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import choices
    from fxtlab.apps.research.manual.common.bars import atr, load_bars
    from fxtlab.apps.research.manual.common.pivots import zigzag
    from fxtlab.apps.research.manual.p01_sr_zones import PROJECT
    from fxtlab.apps.research.manual.p01_sr_zones.sr import held_summary, walk_forward, zones_at
    return PROJECT, atr, choices, get_lake, go, held_summary, load_bars, mo, np, pl, walk_forward, zigzag, zones_at


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: support/resistance zones

    1. **Pivots**: zigzag swing highs/lows. A pivot only counts from the bar where price had
       reversed by the threshold (its *confirmation*), not from the peak itself.
    2. **Zones**: pivot prices known at bar `as_of` (only from the last `lookback` days, if set),
       merged while within `width` of each other and no wider than `max width`, at least 2 touches,
       ranked by recency-weighted touch count.
    3. **Tests**: after `as_of`, the first time price comes back into each zone: did it bounce
       (`held`) or close through (`broke`)? Same test on random zones of the same widths.
    """)
    return


@app.cell
def _(get_lake):
    lake = get_lake()
    return (lake,)


@app.cell
def _(choices, lake, mo):
    _opts = choices(lake, "symbol", "derived", source="dukascopy", market="forex")
    symbol = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="symbol", searchable=True)
    return (symbol,)


@app.cell
def _(choices, lake, mo, symbol):
    _opts = choices(lake, "interval", "derived", source="dukascopy", market="forex",
                    symbol=symbol.value) if symbol.value else []
    interval = mo.ui.dropdown(options=_opts, value="1HOUR" if "1HOUR" in _opts else (_opts[0] if _opts else None),
                              label="bar interval")
    return (interval,)


@app.cell
def _(choices, interval, lake, mo, symbol):
    _opts = [str(y) for y in choices(lake, "year", "derived", source="dukascopy", market="forex",
                                     symbol=symbol.value, interval=interval.value)] if interval.value else []
    years = mo.ui.multiselect(options=_opts, value=_opts[-2:], label="year(s)")
    return (years,)


@app.cell
def _(mo):
    mode = mo.ui.dropdown(options=["atr", "pct"], value="atr", label="zigzag threshold")
    thr_atr = mo.ui.slider(1.0, 10.0, step=0.5, value=4.0, label="ATR multiple", show_value=True)
    thr_pct = mo.ui.slider(0.1, 3.0, step=0.1, value=0.5, label="percent", show_value=True)
    width = mo.ui.slider(0.1, 2.0, step=0.1, value=0.5, label="zone width (x ATR)", show_value=True)
    react = mo.ui.slider(0.25, 3.0, step=0.25, value=1.0, label="react (x ATR)", show_value=True)
    max_width = mo.ui.slider(0.0, 6.0, step=0.25, value=0.75, label="max zone width (x ATR, 0 = no cap)",
                             show_value=True)
    lookback_days = mo.ui.slider(0, 1460, step=30, value=365, label="lookback (days, 0 = all history)",
                                 show_value=True)
    as_of = mo.ui.slider(0.1, 0.95, step=0.01, value=0.6, label="as_of (fraction of data)", show_value=True)
    view = mo.ui.dropdown(options=["around as_of", "whole selection"], value="around as_of", label="chart shows")
    view_before = mo.ui.slider(7, 365, step=7, value=56, label="days before as_of", show_value=True)
    view_after = mo.ui.slider(7, 365, step=7, value=28, label="days after as_of", show_value=True)
    return as_of, lookback_days, max_width, mode, react, thr_atr, thr_pct, view, view_after, view_before, width


@app.cell
def _(as_of, interval, lookback_days, max_width, mo, mode, react, symbol, thr_atr, thr_pct, view, view_after,
      view_before, width, years):
    mo.vstack([
        mo.md("### Data and settings"),
        mo.hstack([symbol, interval, years], justify="start", gap=2),
        mo.hstack([mode, thr_atr, thr_pct], justify="start", gap=2),
        mo.hstack([width, max_width, lookback_days], justify="start", gap=2),
        mo.hstack([react, as_of], justify="start", gap=2),
        mo.hstack([view, view_before, view_after], justify="start", gap=2),
    ])
    return


@app.cell
def _(atr, interval, lake, load_bars, mo, symbol, years):
    mo.stop(not (symbol.value and interval.value and years.value), mo.md("_Pick a symbol, interval and year(s)._"))
    bars = load_bars(lake, symbol.value, interval.value, [int(y) for y in years.value])
    a = atr(bars, span=14)
    # bars per calendar day, from the data (weekends and gaps included), to turn days into bars
    bars_per_day = bars.height / max((bars["time"].max() - bars["time"].min()).total_seconds() / 86400, 1.0)
    mo.md(f"**{symbol.value} {interval.value}**: {bars.height:,} bars, "
          f"{bars['time'].min():%Y-%m-%d} → {bars['time'].max():%Y-%m-%d} (~{bars_per_day:.1f} bars/day)")
    return a, bars, bars_per_day


@app.cell
def _(bars, mode, thr_atr, thr_pct, zigzag):
    piv = (zigzag(bars, atr_mult=thr_atr.value) if mode.value == "atr"
           else zigzag(bars, pct=thr_pct.value / 100))
    return (piv,)


@app.cell
def _(bars_per_day, lookback_days, max_width):
    lookback = int(lookback_days.value * bars_per_day) or None     # bars; None = all history
    max_w = max_width.value or None                                 # x ATR; None = no cap
    return lookback, max_w


@app.cell
def _(a, as_of, bars, lookback, max_w, piv, width, zones_at):
    t_as_of = int(as_of.value * (bars.height - 1))
    zones = zones_at(piv, t_as_of, width=width.value * a[t_as_of], lookback=lookback,
                     max_width=None if max_w is None else max_w * a[t_as_of])
    return t_as_of, zones


@app.cell
def _(bars, bars_per_day, go, lookback, pl, piv, t_as_of, view, view_after, view_before, zones):
    if view.value == "whole selection":
        _lo, _hi = 0, bars.height
    else:
        _lo = max(0, t_as_of - int(view_before.value * bars_per_day))
        _hi = min(bars.height, t_as_of + int(view_after.value * bars_per_day))
    _b = bars.slice(_lo, _hi - _lo)
    _fig = go.Figure()
    _fig.add_trace(go.Scatter(x=_b["time"], y=_b["close"], mode="lines", name="close",
                              line={"width": 1, "color": "#555"}))
    _p = piv.filter(pl.col("idx").is_between(_lo, _hi - 1))
    for _k, _name, _c in ((1, "swing high", "#d62728"), (-1, "swing low", "#2ca02c")):
        _s = _p.filter(pl.col("kind") == _k)
        _fig.add_trace(go.Scatter(x=_s["time"], y=_s["price"], mode="markers", name=_name,
                                  marker={"color": _c, "size": 7}))
    for _z in zones.head(8).iter_rows(named=True):
        _fig.add_hrect(y0=_z["low"], y1=_z["high"], fillcolor="#1f77b4", opacity=0.15 + 0.05 * min(_z["touches"], 6),
                       line_width=0)
    _fig.add_vline(x=bars["time"][t_as_of], line_dash="dot", line_color="#888")
    if lookback is not None and t_as_of - lookback > _lo:            # where the pivots for these zones start
        _fig.add_vline(x=bars["time"][t_as_of - lookback], line_dash="dash", line_color="#bbb")
    _fig.update_layout(template="plotly_white", height=480,
                       title="top 8 zones known at the dotted line (pivots from after the dashed line)",
                       margin={"l": 60, "r": 20, "t": 50, "b": 30})
    _fig
    return


@app.cell
def _(mo, zones):
    mo.vstack([mo.md(f"**{zones.height} zones** at as_of, best first"), mo.ui.table(zones, page_size=10, selection=None)])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Do zones hold more than random levels?

    Walk `as_of` forward every `step` bars. At each stop: the top `k` zones (settings above), and
    `k` random zones of the same widths placed in the price range of the last 500 bars. Test each
    over the next `horizon` bars. Nothing here is out of sample yet: pick the settings on early
    years, then report later ones.
    """)
    return


@app.cell
def _(mo):
    step = mo.ui.slider(24, 480, step=24, value=120, label="step (bars)", show_value=True)
    horizon = mo.ui.slider(24, 720, step=24, value=240, label="horizon (bars)", show_value=True)
    top_k = mo.ui.slider(1, 10, step=1, value=4, label="top k zones", show_value=True)
    mo.hstack([step, horizon, top_k], justify="start", gap=2)
    return horizon, step, top_k


@app.cell
def _(a, bars, horizon, lookback, max_w, piv, react, step, top_k, walk_forward, width):
    walk = walk_forward(bars, piv, a, width=width.value, react=react.value, lookback=lookback, max_width=max_w,
                        step=step.value, horizon=horizon.value, top_k=top_k.value)
    return (walk,)


@app.cell
def _(held_summary, mo, walk):
    mo.stop(walk.is_empty(), mo.md("_Not enough data for the walk-forward._"))
    _all = walk.group_by("kind", "outcome").len().sort("kind", "outcome")
    mo.vstack([mo.md("**Held rate, zones vs random**"), held_summary(walk), mo.md("All outcomes"), _all])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Which lookback?

    The same walk-forward for several lookbacks (other settings as above). `edge` is the zones'
    held rate minus the random zones' held rate. Choose on early years and several pairs, then
    check the choice on later years; picking the best row here and reporting it is overfitting.
    """)
    return


@app.cell
def _(mo):
    run_lookbacks = mo.ui.run_button(label="compare lookbacks")
    run_lookbacks
    return (run_lookbacks,)


@app.cell
def _(a, bars, bars_per_day, held_summary, horizon, max_w, mo, piv, pl, react, run_lookbacks, step, top_k,
      walk_forward, width):
    mo.stop(not run_lookbacks.value, mo.md("_Press the button: one walk-forward per lookback._"))
    _rows = []
    for _days in (90, 180, 365, 730, 1460, 0):
        _w = walk_forward(bars, piv, a, width=width.value, react=react.value, max_width=max_w,
                          lookback=int(_days * bars_per_day) or None,
                          step=step.value, horizon=horizon.value, top_k=top_k.value)
        _s = held_summary(_w)
        if _s.is_empty():
            continue
        _get = lambda k, c, _s=_s: (_s.filter(pl.col("kind") == k)[c].to_list() or [None])[0]
        _z, _r = _get("zones", "held_rate"), _get("random", "held_rate")
        _rows.append({"lookback_days": str(_days) if _days else "all", "tests": _get("zones", "resolved_tests"),
                      "held_zones": _z, "held_random": _r,
                      "edge": None if _z is None or _r is None else round(_z - _r, 3)})
    pl.DataFrame(_rows, strict=False)
    return


if __name__ == "__main__":
    app.run()
