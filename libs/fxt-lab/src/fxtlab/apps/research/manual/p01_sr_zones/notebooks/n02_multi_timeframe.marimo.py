import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="manual/p01_sr_zones: multi-timeframe")


@app.cell
def _():
    import marimo as mo
    import plotly.graph_objects as go
    import polars as pl

    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import choices
    from fxtlab.apps.research.manual.common.bars import atr, load_bars
    from fxtlab.apps.research.manual.p01_sr_zones import PROJECT
    from fxtlab.apps.research.manual.p01_sr_zones.mtf import timeframe, zones_multi
    from fxtlab.apps.research.manual.p01_sr_zones.sr import held_summary, walk_forward_fn, zones_at
    return (PROJECT, atr, choices, get_lake, go, held_summary, load_bars, mo, pl, timeframe, walk_forward_fn,
            zones_at, zones_multi)


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: zones from several candle durations

    The same zigzag → zones method, run on longer candles too (4h, daily, weekly), each with its own
    ATR, so a daily zone is wider and built from bigger swings than an hourly one. Each timeframe
    gets a **weight** (larger candles weigh more), and each zone a **confluence** count: how many
    other timeframes have a zone overlapping it.

    Longer candles are **resampled from the base bars** here (UTC buckets), until longer bars are
    generated in the lake. A higher-timeframe pivot only counts once its confirming candle has
    *closed*, so no timeframe sees ahead of the base bars.

    The question for the walk-forward at the bottom: do higher-timeframe zones, heavier-weighted
    zones, or zones with confluence hold more often than random levels, and more than plain
    base-timeframe zones?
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
                              label="base interval")
    return (interval,)


@app.cell
def _(choices, interval, lake, mo, symbol):
    _opts = [str(y) for y in choices(lake, "year", "derived", source="dukascopy", market="forex",
                                     symbol=symbol.value, interval=interval.value)] if interval.value else []
    years = mo.ui.multiselect(options=_opts, value=_opts[-3:], label="year(s)")
    return (years,)


@app.cell
def _(mo):
    # name -> polars duration (None = the base bars)
    TIMEFRAMES = {"base": None, "4h": "4h", "1d": "1d", "1w": "1w"}
    tf_pick = mo.ui.multiselect(options=list(TIMEFRAMES), value=["base", "4h", "1d"], label="timeframes")
    w_base = mo.ui.slider(0.0, 10.0, step=0.5, value=1.0, label="weight base", show_value=True)
    w_4h = mo.ui.slider(0.0, 10.0, step=0.5, value=2.0, label="weight 4h", show_value=True)
    w_1d = mo.ui.slider(0.0, 10.0, step=0.5, value=4.0, label="weight 1d", show_value=True)
    w_1w = mo.ui.slider(0.0, 10.0, step=0.5, value=8.0, label="weight 1w", show_value=True)
    day_offset = mo.ui.dropdown(options={"00:00 UTC": "0h", "17:00 New York (winter)": "-2h",
                                         "17:00 New York (summer)": "-3h"},
                                value="00:00 UTC", label="daily/weekly candle close")
    return TIMEFRAMES, day_offset, tf_pick, w_1d, w_1w, w_4h, w_base


@app.cell
def _(mo):
    thr_atr = mo.ui.slider(1.0, 10.0, step=0.5, value=4.0, label="zigzag ATR multiple (each tf)", show_value=True)
    width = mo.ui.slider(0.1, 2.0, step=0.1, value=0.5, label="zone width (x tf ATR)", show_value=True)
    max_width = mo.ui.slider(0.0, 6.0, step=0.25, value=0.75, label="max width (x tf ATR, 0 = no cap)",
                             show_value=True)
    lookback_days = mo.ui.slider(0, 1460, step=30, value=730, label="lookback (days, 0 = all)", show_value=True)
    as_of = mo.ui.slider(0.1, 0.95, step=0.01, value=0.8, label="as_of (fraction of data)", show_value=True)
    top_n = mo.ui.slider(1, 30, step=1, value=12, label="zones on chart", show_value=True)
    return as_of, lookback_days, max_width, thr_atr, top_n, width


@app.cell
def _(as_of, day_offset, interval, lookback_days, max_width, mo, symbol, tf_pick, thr_atr, top_n, w_1d, w_1w,
      w_4h, w_base, width, years):
    mo.vstack([
        mo.md("### Data and settings"),
        mo.hstack([symbol, interval, years], justify="start", gap=2),
        mo.hstack([tf_pick, day_offset], justify="start", gap=2),
        mo.hstack([w_base, w_4h, w_1d, w_1w], justify="start", gap=2),
        mo.hstack([thr_atr, width, max_width], justify="start", gap=2),
        mo.hstack([lookback_days, as_of, top_n], justify="start", gap=2),
    ])
    return


@app.cell
def _(atr, interval, lake, load_bars, mo, symbol, years):
    mo.stop(not (symbol.value and interval.value and years.value), mo.md("_Pick a symbol, interval and year(s)._"))
    bars = load_bars(lake, symbol.value, interval.value, [int(y) for y in years.value])
    a = atr(bars, span=14)
    bars_per_day = bars.height / max((bars["time"].max() - bars["time"].min()).total_seconds() / 86400, 1.0)
    mo.md(f"**{symbol.value} {interval.value}**: {bars.height:,} base bars, "
          f"{bars['time'].min():%Y-%m-%d} → {bars['time'].max():%Y-%m-%d}")
    return a, bars, bars_per_day


@app.cell
def _(TIMEFRAMES, bars, day_offset, tf_pick, thr_atr, timeframe):
    tfs = {
        _name: timeframe(bars, TIMEFRAMES[_name], atr_mult=thr_atr.value,
                         offset=day_offset.value if _name in ("1d", "1w") else "0h")
        for _name in TIMEFRAMES if _name in tf_pick.value
    }
    return (tfs,)


@app.cell
def _(bars_per_day, lookback_days, max_width, mo, pl, tfs, w_1d, w_1w, w_4h, w_base):
    weights = {"base": w_base.value, "4h": w_4h.value, "1d": w_1d.value, "1w": w_1w.value}
    lookback = int(lookback_days.value * bars_per_day) or None
    max_w = max_width.value or None
    mo.vstack([
        mo.md("**Pivots per timeframe**"),
        pl.DataFrame([{"tf": _n, "candles": _t.candles.height, "pivots": _t.pivots.height,
                       "median_leg": round(float(_t.pivots["leg"].abs().median() or 0), 4)}
                      for _n, _t in tfs.items()]),
    ])
    return lookback, max_w, weights


@app.cell
def _(as_of, bars, lookback, max_w, tfs, weights, width, zones_multi):
    t_as_of = int(as_of.value * (bars.height - 1))
    zones = zones_multi(tfs, t_as_of, width=width.value, max_width=max_w, lookback=lookback, weights=weights)
    return t_as_of, zones


@app.cell
def _(bars, go, t_as_of, top_n, zones):
    _colors = {"base": "#1f77b4", "4h": "#2ca02c", "1d": "#ff7f0e", "1w": "#d62728"}
    _fig = go.Figure()
    _fig.add_trace(go.Scatter(x=bars["time"], y=bars["close"], mode="lines", name="close",
                              line={"width": 1, "color": "#555"}))
    _shown = zones.head(top_n.value) if not zones.is_empty() else zones
    _x0, _x1 = bars["time"][0], bars["time"][-1]
    for _z in _shown.iter_rows(named=True):
        _fig.add_shape(type="rect", x0=_x0, x1=_x1, y0=_z["low"], y1=_z["high"], line_width=0,
                       fillcolor=_colors.get(_z["tf"], "#888"), opacity=min(0.1 + 0.03 * _z["weight"], 0.45))
    for _tf, _c in _colors.items():                     # legend entries for the zone colours
        if not _shown.is_empty() and _tf in _shown["tf"].to_list():
            _fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=f"{_tf} zone",
                                      marker={"color": _c, "size": 10, "symbol": "square"}))
    _fig.add_vline(x=bars["time"][t_as_of], line_dash="dot", line_color="#888")
    _fig.update_layout(template="plotly_white", height=520, margin={"l": 60, "r": 20, "t": 50, "b": 30},
                       title=f"top {top_n.value} zones by weighted score, known at the dotted line "
                             "(whole selection shown)")
    _fig
    return


@app.cell
def _(mo, zones):
    mo.vstack([mo.md(f"**{zones.height} zones** across timeframes, by weighted score"),
               mo.ui.table(zones, page_size=12, selection=None)])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Do they hold? By timeframe, weight and confluence

    Walk-forward as in n01, with `react` in **base** ATR so outcomes are comparable across
    timeframes. Three sets, each against its own random control of the same widths:

    - **per timeframe**: the top `k` zones of each timeframe on its own
    - **combined**: the top `k` by weighted score across timeframes
    - the combined tests split by **confluence** (0 vs ≥ 1 other timeframe overlapping)
    """)
    return


@app.cell
def _(mo):
    step = mo.ui.slider(24, 480, step=24, value=120, label="step (bars)", show_value=True)
    horizon = mo.ui.slider(24, 720, step=24, value=240, label="horizon (bars)", show_value=True)
    top_k = mo.ui.slider(1, 10, step=1, value=4, label="top k zones", show_value=True)
    react = mo.ui.slider(0.25, 3.0, step=0.25, value=1.0, label="react (x base ATR)", show_value=True)
    mo.hstack([step, horizon, top_k, react], justify="start", gap=2)
    return horizon, react, step, top_k


@app.cell
def _(mo):
    run_walk = mo.ui.run_button(label="run walk-forward")
    run_walk
    return (run_walk,)


@app.cell
def _(a, bars, horizon, lookback, max_w, mo, pl, react, run_walk, step, tfs, top_k, walk_forward_fn, weights,
      width, zones_at, zones_multi):
    mo.stop(not run_walk.value, mo.md("_Press the button: one walk-forward per timeframe, plus combined._"))
    _kw = {"react": react.value, "step": step.value, "horizon": horizon.value, "top_k": top_k.value}
    _parts = []
    for _name, _tf in tfs.items():
        def _fn(t, _tf=_tf, _name=_name):
            _s = _tf.scale[t]
            return zones_at(_tf.pivots, t, width=width.value * _s, lookback=lookback,
                            max_width=None if max_w is None else max_w * _s).with_columns(pl.lit(_name).alias("tf"))
        _parts.append(walk_forward_fn(bars, a, _fn, **_kw).with_columns(pl.lit(_name).alias("set")))
    _comb = walk_forward_fn(
        bars, a, lambda t: zones_multi(tfs, t, width=width.value, max_width=max_w, lookback=lookback,
                                       weights=weights), **_kw)
    walk_tf = pl.concat([p for p in _parts if not p.is_empty()], how="diagonal") if _parts else pl.DataFrame()
    walk_comb = _comb
    return walk_comb, walk_tf


@app.cell
def _(held_summary, mo, pl, walk_comb, walk_tf):
    _conf = (walk_comb.filter(pl.col("kind") == "zones")
             .with_columns(pl.when(pl.col("confluence") > 0).then(pl.lit("≥1")).otherwise(pl.lit("0"))
                           .alias("confluence_group"))
             if not walk_comb.is_empty() and "confluence" in walk_comb.columns else pl.DataFrame())
    mo.vstack([
        mo.md("**Per timeframe** (zones vs random)"), held_summary(walk_tf, ("set", "kind")),
        mo.md("**Combined, top k by weighted score**"), held_summary(walk_comb, ("kind",)),
        mo.md("**Combined zones by source timeframe**"),
        held_summary(walk_comb.filter(pl.col("kind") == "zones"), ("tf",)) if not walk_comb.is_empty() else None,
        mo.md("**Combined zones by confluence**"),
        held_summary(_conf, ("confluence_group",)) if not _conf.is_empty() else None,
    ])
    return


if __name__ == "__main__":
    app.run()
