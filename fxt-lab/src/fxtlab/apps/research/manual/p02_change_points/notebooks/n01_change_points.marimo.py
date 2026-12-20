import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="manual/p02_change_points")


@app.cell
def _():
    import marimo as mo
    import numpy as np
    import plotly.graph_objects as go
    import polars as pl
    from plotly.subplots import make_subplots

    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import choices
    from fxtlab.apps.research.manual.common.bars import load_bars
    from fxtlab.apps.research.manual.p02_change_points import PROJECT
    from fxtlab.apps.research.manual.p02_change_points.changepoints import (
        binseg, bocpd, online_changes, segments_frame,
    )
    return (PROJECT, binseg, bocpd, choices, get_lake, go, load_bars, make_subplots, mo, np, online_changes, pl,
            segments_frame)


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: change points

    - **Online (BOCPD)**: at each bar, the probability distribution of "bars since the last regime
      change", from data up to that bar only. When the most likely run length collapses, a change is
      *detected*; it is *placed* that many bars back. The gap is the detection lag.
    - **Offline (binary segmentation)**: splits the whole series where the fit improves most. It sees
      the future, so it labels history; it is the yardstick for BOCPD, never a signal.

    Returns mostly change in **volatility**; trend shows up better as changes in the **slope of log price**.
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
    years = mo.ui.multiselect(options=_opts, value=_opts[-1:], label="year(s)")
    return (years,)


@app.cell
def _(mo):
    hazard = mo.ui.slider(24, 2000, step=24, value=240, label="expected run length 1/hazard (bars)", show_value=True)
    min_drop = mo.ui.slider(5, 200, step=5, value=24, label="detect: run-length drop ≥", show_value=True)
    penalty = mo.ui.slider(1.0, 20.0, step=0.5, value=5.0, label="offline penalty", show_value=True)
    min_size = mo.ui.slider(12, 480, step=12, value=48, label="offline min segment (bars)", show_value=True)
    return hazard, min_drop, min_size, penalty


@app.cell
def _(hazard, interval, min_drop, min_size, mo, penalty, symbol, years):
    mo.vstack([
        mo.md("### Data and settings"),
        mo.hstack([symbol, interval, years], justify="start", gap=2),
        mo.hstack([hazard, min_drop], justify="start", gap=2),
        mo.hstack([penalty, min_size], justify="start", gap=2),
    ])
    return


@app.cell
def _(interval, lake, load_bars, mo, np, symbol, years):
    mo.stop(not (symbol.value and interval.value and years.value), mo.md("_Pick a symbol, interval and year(s)._"))
    bars = load_bars(lake, symbol.value, interval.value, [int(y) for y in years.value])
    logp = np.log(bars["close"].to_numpy())
    r = np.diff(logp)                         # r[k] is the return into bar k+1
    mo.md(f"**{symbol.value} {interval.value}**: {bars.height:,} bars")
    return bars, logp, r


@app.cell
def _(bocpd, hazard, min_drop, online_changes, r):
    run = bocpd(r, hazard=1 / hazard.value)
    online = online_changes(run, min_drop=min_drop.value)
    return online, run


@app.cell
def _(binseg, logp, min_size, penalty, r, segments_frame):
    off_vol = binseg(r, "meanvar", penalty=penalty.value, min_size=min_size.value)
    off_trend = binseg(logp, "linear", penalty=penalty.value, min_size=min_size.value)
    seg_vol = segments_frame(r, off_vol)
    seg_trend = segments_frame(logp, off_trend)
    return off_trend, off_vol, seg_trend, seg_vol


@app.cell
def _(bars, make_subplots, off_trend, off_vol, online, run):
    _t = bars["time"]
    _fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.65, 0.35], vertical_spacing=0.04)
    _fig.add_scatter(x=_t, y=bars["close"], mode="lines", name="close", line={"width": 1, "color": "#555"}, row=1, col=1)
    for _k in off_trend:
        _fig.add_vline(x=_t[_k], line_color="#ff7f0e", line_width=1, opacity=0.6, row=1, col=1)
    for _k in off_vol:
        _fig.add_vline(x=_t[_k + 1], line_color="#9467bd", line_width=1, line_dash="dot", opacity=0.6, row=1, col=1)
    _det = online["detect_t"].to_numpy() + 1
    _fig.add_scatter(x=_t.gather(_det), y=bars["close"].gather(_det), mode="markers", name="online detection",
                     marker={"symbol": "x", "size": 8, "color": "#d62728"}, row=1, col=1)
    _fig.add_scatter(x=_t[1:], y=run["map_rl"], mode="lines", name="BOCPD map run length",
                     line={"width": 1, "color": "#1f77b4"}, row=2, col=1)
    _fig.update_layout(template="plotly_white", height=600, margin={"l": 60, "r": 20, "t": 50, "b": 30},
                       title="orange: offline trend breaks · purple dotted: offline vol breaks · red x: online detections")
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## How late, and how often wrong, is the online detector?

    Each offline volatility break is matched with the first online detection within `window` bars after
    it. Unmatched detections are false alarms (relative to this yardstick, which is itself a model).
    """)
    return


@app.cell
def _(mo):
    window = mo.ui.slider(6, 240, step=6, value=48, label="match window (bars)", show_value=True)
    window
    return (window,)


@app.cell
def _(mo, np, off_vol, online, pl, window):
    _det = online["detect_t"].to_numpy()
    _used = np.zeros(len(_det), dtype=bool)
    _rows = []
    for _k in off_vol:
        _m = np.flatnonzero((_det >= _k) & (_det < _k + window.value) & ~_used)
        if len(_m):
            _used[_m[0]] = True
        _rows.append({"offline_break": _k, "detected": bool(len(_m)), "lag": int(_det[_m[0]] - _k) if len(_m) else None})
    _match = pl.DataFrame(_rows, schema={"offline_break": pl.Int64, "detected": pl.Boolean, "lag": pl.Int64})
    _hit = _match["detected"].mean() if _match.height else None
    mo.vstack([
        mo.md(f"**{len(off_vol)} offline vol breaks**, **{len(_det)} online detections**. "
              f"Hit rate {_hit if _hit is None else round(_hit, 2)}, "
              f"median lag {_match['lag'].median()} bars, false alarms {int((~_used).sum())}."),
        _match,
    ])
    return


@app.cell
def _(mo, seg_trend, seg_vol):
    mo.vstack([
        mo.md("**Offline segments**: returns (mean/vol regimes) and log price (trend slopes)"),
        mo.hstack([seg_vol, seg_trend], justify="start", gap=2),
    ])
    return


if __name__ == "__main__":
    app.run()
