import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="examples/p01_query")


@app.cell
def _():
    import marimo as mo
    import plotly.graph_objects as go
    import polars as pl

    from fxtlab.research.plots import gap_breaks
    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import (
        LakeSelection,
        choices,
        describe_columns,
        lake_keys,
        layers_for,
        summary,
        time_col,
    )
    from fxtlab.apps.research.examples.p01_query import PROJECT

    return (
        LakeSelection,
        PROJECT,
        choices,
        describe_columns,
        gap_breaks,
        get_lake,
        go,
        lake_keys,
        layers_for,
        mo,
        pl,
        summary,
        time_col,
    )


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(f"""
    # {PROJECT.key}: querying the data lake

    The lake is reached through `fxtlake.services.get_lake()`. Every picker below only
    offers values that exist as files in the lake, and each one narrows the next:

    **source → market → symbol(s) → interval → year(s) → layer**

    Same selection as the CLI:
    `pixi run research examples p01_query query -b … -m … -i … -t … -y … -n …`
    """)
    return


@app.cell
def _(get_lake, lake_keys, mo, pl):
    lake = get_lake()

    # one row per dataset: what the lake holds
    _rows: dict = {}
    for _lt, _k in lake_keys(lake):
        _rows.setdefault((_lt, _k.source, _k.market, _k.symbol, _k.interval), []).append(_k.year)
    contents = pl.DataFrame(
        [
            {"layer": k[0], "source": k[1], "market": k[2], "symbol": k[3], "interval": k[4],
             "years": f"{min(v)}-{max(v)}" if len(v) > 1 else f"{v[0]}", "files": len(v)}
            for k, v in sorted(_rows.items())
        ]
    )
    mo.vstack([mo.md(f"**Lake:** `{lake.root}`"), contents])
    return (lake,)


@app.cell
def _(choices, lake, mo):
    _opts = choices(lake, "source")
    source = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="source")
    return (source,)


@app.cell
def _(choices, lake, mo, source):
    _opts = choices(lake, "market", source=source.value) if source.value else []
    market = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="market")
    return (market,)


@app.cell
def _(choices, lake, market, mo, source):
    _opts = choices(lake, "symbol", source=source.value, market=market.value) if market.value else []
    symbols = mo.ui.multiselect(options=_opts, value=_opts[:1], label="symbol(s)")
    return (symbols,)


@app.cell
def _(choices, lake, market, mo, source, symbols):
    _opts = (
        choices(lake, "interval", source=source.value, market=market.value, symbol=symbols.value)
        if symbols.value else []
    )
    _default = "1HOUR" if "1HOUR" in _opts else (_opts[0] if _opts else None)
    interval = mo.ui.dropdown(options=_opts, value=_default, label="interval")
    return (interval,)


@app.cell
def _(choices, interval, lake, market, mo, source, symbols):
    _opts = (
        [str(y) for y in choices(lake, "year", source=source.value, market=market.value,
                                 symbol=symbols.value, interval=interval.value)]
        if interval.value else []
    )
    years = mo.ui.multiselect(options=_opts, value=_opts[-1:], label="year(s)")
    return (years,)


@app.cell
def _(interval, lake, layers_for, market, mo, source, symbols, years):
    _opts = (
        layers_for(lake, source=source.value, market=market.value, symbol=symbols.value,
                   interval=interval.value, year=[int(y) for y in years.value])
        if years.value else []
    )
    layer = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="layer")
    return (layer,)


@app.cell
def _(mo):
    # in a cell of their own: a widget created in a cell that depends on the pickers is
    # recreated (value reset) whenever a picker changes, and a fresh run button reads False
    limit = mo.ui.number(start=0, stop=10_000_000, step=500, value=1000, label="rows (0 = no limit)")
    run = mo.ui.run_button(label="Query")
    return limit, run


@app.cell
def _(interval, layer, limit, market, mo, run, source, symbols, years):
    mo.vstack([
        mo.md("### Selection"),
        mo.hstack([source, market, symbols], justify="start", gap=2),
        mo.hstack([interval, years, layer], justify="start", gap=2),
        mo.hstack([limit, run], justify="start", gap=2),
    ])
    return


@app.cell
def _(
    LakeSelection,
    interval,
    lake,
    layer,
    limit,
    market,
    mo,
    run,
    source,
    summary,
    symbols,
    years,
):
    mo.stop(not run.value, mo.md("_Pick a selection and press **Query**._"))
    mo.stop(not (symbols.value and years.value and layer.value), mo.md("_Selection incomplete._"))

    sel = LakeSelection(
        layer=layer.value,
        source=source.value,
        market=market.value,
        symbols=tuple(symbols.value),
        interval=interval.value,
        years=tuple(int(y) for y in years.value),
    )
    full = sel.scan(lake)                                    # whole selection, lazy
    per_file = summary(full)                                 # rows / time range per file
    df = (full.head(limit.value) if limit.value else full).collect()
    return df, per_file, sel


@app.cell(hide_code=True)
def _(df, lake, mo, per_file, sel, time_col):
    _t = time_col(df.columns)
    mo.md(f"""
    ## Summary

    **{sel.label()}**

    | | |
    |---|---|
    | files | {len(sel.files(lake))} |
    | rows in selection | {per_file["rows"].sum():,} |
    | rows pulled | {df.height:,} |
    | pulled time range | {df[_t].min() if _t else "—"} → {df[_t].max() if _t else "—"} |
    """)
    return


@app.cell
def _(describe_columns, df, mo, per_file, pl):
    mo.vstack([
        mo.md("**Per file**"), per_file,
        mo.md("**describe** (pulled rows, one row per column)"),
        describe_columns(df).with_columns(pl.exclude("column").round(6)),
    ])
    return


@app.cell
def _(df, mo):
    mo.vstack([mo.md(f"## First {df.height:,} rows"), mo.ui.table(df, page_size=15, selection=None)])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Plot

    Plotted from the pulled rows; raise **rows** above for a longer span.
    Weekend/holiday gaps are collapsed. **normalize** rebases each symbol to 1.0
    at its first row so pairs on different scales can share an axis.
    """)
    return


@app.cell
def _(df, mo):
    _numeric = [c for c, dt in df.schema.items() if dt.is_numeric() and c != "year"]
    _default = [c for c in ("mid_close", "bidPrice", "askPrice") if c in _numeric][:2] or _numeric[:1]
    y_cols = mo.ui.multiselect(options=_numeric, value=_default, label="y column(s)")
    _ohlc = all(c in df.columns for c in ("mid_open", "mid_high", "mid_low", "mid_close"))
    kind = mo.ui.radio(options=["line", "candles"] if _ohlc else ["line"], value="line", label="kind", inline=True)
    normalize = mo.ui.switch(label="normalize", value=False)
    mo.hstack([y_cols, kind, normalize], justify="start", gap=2)
    return kind, normalize, y_cols


@app.cell
def _(df, gap_breaks, go, kind, mo, normalize, pl, sel, time_col, y_cols):
    _t = time_col(df.columns)
    mo.stop(_t is None or df.is_empty(), mo.md("_Nothing to plot._"))

    # SVG traces support collapsed weekend gaps (rangebreaks); WebGL is faster but doesn't
    _big = df.height > 60_000
    _Line = go.Scattergl if _big else go.Scatter

    _fig = go.Figure()
    for _sym in df["symbol"].unique(maintain_order=True).to_list():
        _d = df.filter(pl.col("symbol") == _sym).sort(_t)
        if kind.value == "candles":
            _o, _h, _l, _c = (_d[c] for c in ("mid_open", "mid_high", "mid_low", "mid_close"))
            _s = _o[0] if normalize.value else 1.0
            _fig.add_trace(go.Candlestick(
                x=_d[_t].to_list(), open=(_o / _s).to_list(), high=(_h / _s).to_list(),
                low=(_l / _s).to_list(), close=(_c / _s).to_list(), name=f"{_sym} mid",
            ))
        else:
            for _col in y_cols.value:
                _y = _d[_col] / _d[_col][0] if normalize.value else _d[_col]
                _fig.add_trace(_Line(x=_d[_t].to_list(), y=_y.to_list(), mode="lines",
                                            name=f"{_sym} {_col}", line=dict(width=1.2)))

    _fig.update_layout(template="plotly_white", height=520, title=sel.label(),
                       hovermode="x unified", margin=dict(l=60, r=20, t=50, b=40),
                       xaxis_rangeslider_visible=False)
    if not _big:
        _fig.update_xaxes(rangebreaks=gap_breaks(df[_t].unique().sort()))
    mo.vstack([_fig, mo.md(f"_{df.height:,} rows: WebGL, gaps not collapsed._") if _big else mo.md("")])
    return


if __name__ == "__main__":
    app.run()
