import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="CUSUM + triple barrier")


@app.cell
def _():
    from datetime import UTC, datetime, time, timedelta

    import marimo as mo
    import plotly.graph_objects as go
    import polars as pl

    from fxtlab.research import plots
    from fxtlab.research.components.labelers import TripleBarrierLabeler
    from fxtlab.research.components.samplers import CusumSampler
    from fxtlab.research.core import SymbolKey, preview
    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import choices
    from fxtlab.apps.research.pooled_pairs_process.common.synthetic import fx_bars

    return (
        CusumSampler,
        SymbolKey,
        TripleBarrierLabeler,
        UTC,
        choices,
        datetime,
        fx_bars,
        get_lake,
        go,
        mo,
        pl,
        plots,
        preview,
        time,
        timedelta,
    )


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # CUSUM sampling + triple-barrier labeling

    ```
    bars ──► sampler/cusum@1 ──► events ──► labeler/triple_barrier@1 ──► labels (side, outcome, target)
              preview(...)       plots.price_events    preview(..., upstream={"events": ...})
                                                       plots.labels_figure / event_figure
    ```

    Change any control and everything below it recomputes. `preview` runs each component in memory
    through the same checks a stored build uses. Synthetic bars by default; switch to lake bars below.
    """)
    return


@app.cell
def _(mo):
    use_lake = mo.ui.switch(label="use lake bars (else synthetic)", value=False)
    use_lake
    return (use_lake,)


@app.cell
def _(choices, get_lake, mo):
    lake = get_lake()
    _opts = choices(lake, "symbol", "derived", source="dukascopy", market="forex", interval="1MIN")
    lake_symbol = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="symbol", searchable=True)
    return lake, lake_symbol


@app.cell
def _(choices, lake, lake_symbol, mo, use_lake):
    _opts = ([str(y) for y in choices(lake, "year", "derived", source="dukascopy", market="forex",
                                      symbol=lake_symbol.value, interval="1MIN")] if lake_symbol.value else [])
    lake_year = mo.ui.dropdown(options=_opts, value=_opts[-1] if _opts else None, label="year")
    mo.hstack([lake_symbol, lake_year], justify="start") if use_lake.value else None
    return (lake_year,)


@app.cell
def _(SymbolKey, fx_bars, lake, lake_symbol, lake_year, mo, use_lake):
    if use_lake.value:
        mo.stop(not (lake_symbol.value and lake_year.value),
                mo.md("**No 1MIN bars in the lake** (the labeler scans them), or no symbol/year picked."))
        SYMBOL = lake_symbol.value
        _cols = ["time", "mid_open", "mid_high", "mid_low", "mid_close"]

        def _read(interval):
            return lake.scan_df("derived", keys=False, source="dukascopy", market="forex", symbol=SYMBOL,
                                interval=interval, year=int(lake_year.value)).select(_cols).sort("time")

        h1, m1 = _read("1HOUR"), _read("1MIN")
        ds = SymbolKey(source="dukascopy", market="forex", symbol=SYMBOL)
    else:
        m1, h1 = fx_bars(weeks=8)
        SYMBOL = "SYNTH"
        ds = SymbolKey(source="synthetic", market="forex", symbol=SYMBOL)
    return SYMBOL, ds, h1, m1


@app.cell(hide_code=True)
def _(SYMBOL, h1, m1, mo):
    mo.md(f"""
    ## 1. Bars

    **{SYMBOL}**: {h1.height:,} hourly bars, {m1.height:,} minute bars,
    {h1["time"].min():%Y-%m-%d} → {h1["time"].max():%Y-%m-%d}.

    - `h1` (hourly): CUSUM runs on these, and they set barrier widths (vol) and the vertical-barrier clock.
    - `m1` (1MIN): the labeler scans these for the first barrier touch.
    """)
    return


@app.cell
def _(mo):
    # independent of the data, so switching data doesn't reset them
    h_slider = mo.ui.slider(1.5, 6.0, step=0.5, value=3.0, label="CUSUM h", show_value=True)
    k_slider = mo.ui.slider(0.25, 3.0, step=0.25, value=1.0, label="barrier k", show_value=True)
    n_slider = mo.ui.slider(12, 120, step=12, value=48, label="vertical N (hours)", show_value=True)
    side_radio = mo.ui.radio(options=["follow", "fade"], value="follow", label="side rule", inline=True)
    clip_switch = mo.ui.switch(label="clip boxes at exit", value=False)
    bands_switch = mo.ui.switch(label="show bands", value=True)
    return bands_switch, clip_switch, h_slider, k_slider, n_slider, side_radio


@app.cell
def _(h1, mo, timedelta):
    # the window's range comes from the data, so it's (re)made with it
    _first = h1["time"].min().date()
    _last = h1["time"].max().date()
    window = mo.ui.date_range(start=_first, stop=_last,
                              value=(min(_first + timedelta(days=7), _last), min(_first + timedelta(days=12), _last)),
                              label="plot window")
    return (window,)


@app.cell
def _(bands_switch, clip_switch, h_slider, k_slider, mo, n_slider, side_radio, window):
    mo.vstack([
        mo.md("### Controls"),
        mo.hstack([h_slider, k_slider, n_slider], justify="start", gap=2),
        mo.hstack([side_radio, window], justify="start", gap=2),
        mo.hstack([clip_switch, bands_switch], justify="start", gap=2),
    ])
    return


@app.cell
def _(UTC, datetime, time, timedelta, window):
    # the date picker gives dates; the plots want UTC datetimes covering whole days
    start = datetime.combine(window.value[0], time(), UTC)
    end = datetime.combine(window.value[1], time(), UTC) + timedelta(days=1)
    return end, start


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 2. Sampler: `sampler/cusum@1`

    CUSUM decides **when** something is worth looking at. Each hourly return is divided by recent
    volatility (`z`). The sampler keeps running sums of upward and downward `z` and fires an event
    when either passes `h`, then resets both. Hover over a marker to see `ret`, `z` and `vol`.
    """)
    return


@app.cell
def _(CusumSampler, ds, h1, h_slider, preview):
    sampler = CusumSampler(h=h_slider.value)
    events = preview(sampler, bars={"1HOUR": h1}, dataset=ds)
    return events, sampler


@app.cell
def _(end, events, h1, mo, plots, sampler, start):
    _fig = plots.price_events(h1, events.frame, start=start, end=end, title=sampler.label())
    _fig.update_layout(height=450)
    mo.vstack([mo.md(f"**{len(events)} events** in the full data"), _fig,
               mo.ui.table(events.frame, page_size=8, selection=None)])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### How `h` changes the event count

    Higher `h` gives fewer, larger moves.
    """)
    return


@app.cell
def _(CusumSampler, h1, pl, preview):
    pl.DataFrame(
        [{"h": _h, "events": len(preview(CusumSampler(h=_h), bars={"1HOUR": h1}))} for _h in (2, 2.5, 3, 4, 5)]
    ).with_columns((pl.col("events") / (h1.height / 24)).round(2).alias("per_trading_day"))
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 3. Labeler: `labeler/triple_barrier@1`

    Each event gets three barriers:

    - **upper** = `price_t0 · exp(+k·√N·vol)`
    - **lower** = `price_t0 · exp(−k·√N·vol)`
    - **vertical** = the close of the hourly bar `N` bars later (weekends don't count)

    Whichever price touches first (scanned on 1MIN bars) is the `touch`; the side rule turns it into
    an `outcome` (`pt` / `sl` / `timeout`) for that side. The dotted bands show where the barriers
    would sit for an entry at every bar close.
    """)
    return


@app.cell
def _(TripleBarrierLabeler, ds, events, h1, k_slider, m1, n_slider, preview, side_radio):
    labeler = TripleBarrierLabeler(k=k_slider.value, vertical_bars=n_slider.value, side_rule=side_radio.value)
    labels = preview(labeler, bars={"1HOUR": h1, "1MIN": m1}, dataset=ds, upstream={"events": events})
    return labeler, labels


@app.cell
def _(bands_switch, clip_switch, end, h1, labeler, labels, mo, plots, start):
    _fig = plots.labels_figure(labels.frame, h1, start=start, end=end, clip_at_exit=clip_switch.value,
                               bands=labeler.bands(h1) if bands_switch.value else None)
    _fig.update_layout(height=600)
    _counts = labels.frame.group_by("outcome").len().sort("outcome")
    mo.vstack([_fig, mo.md("**Outcomes (all events)**"), _counts, plots.label_outcomes(labels.frame)])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### Barrier width over time

    It's `(1 + k_lower/k)·k·√N·vol` wide (`2·k·√N·vol` when symmetric), so it follows volatility directly.
    """)
    return


@app.cell
def _(go, h1, labeler, plots):
    _b = labeler.bands(h1).drop_nulls()
    _fig = go.Figure(go.Scatter(x=_b["t"].to_list(), y=((_b["upper"] / _b["lower"] - 1) * 100).to_list(),
                                mode="lines"))
    _fig.update_layout(template="plotly_white", title="Barrier width (% of price)", yaxis_title="%", height=300)
    _fig.update_xaxes(rangebreaks=plots.gap_breaks(_b["t"]))
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ### One event up close

    The 1MIN path the labeler actually scanned, inside the event's box.
    """)
    return


@app.cell
def _(labels, mo, pl):
    _f = labels.frame.filter(pl.col("vertical_time").is_not_null()).sort("t0")
    _options = {f"{r['t0']:%Y-%m-%d %H:%M} · {r['outcome']:>7} · {r['event_id']}": r["event_id"]
                for r in _f.iter_rows(named=True)}
    event_picker = mo.ui.dropdown(options=_options, value=next(iter(_options)) if _options else None,
                                  label="event", searchable=True)
    event_picker
    return (event_picker,)


@app.cell
def _(event_picker, h1, labeler, labels, m1, mo, plots):
    mo.stop(event_picker.value is None, mo.md("_No labelable events._"))
    _fig = plots.event_figure(labels.frame, h1, event_picker.value, scan_bars=m1, bands=labeler.bands(h1))
    _fig.update_layout(height=450)
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## 4. Follow vs fade

    Touches don't depend on trade direction: the same touch is a profit-take for one side and a
    stop-loss for the other. In a stored build both side rules share one cached touch scan.
    **follow** trades the way CUSUM fired (momentum). **fade** trades against it (mean reversion).
    """)
    return


@app.cell
def _(TripleBarrierLabeler, ds, events, h1, k_slider, m1, n_slider, pl, preview):
    def _summary(rule):
        lb = preview(TripleBarrierLabeler(k=k_slider.value, vertical_bars=n_slider.value, side_rule=rule),
                     bars={"1HOUR": h1, "1MIN": m1}, dataset=ds, upstream={"events": events})
        f = lb.frame.filter(pl.col("status") == "ok")
        return f.select(
            pl.lit(rule).alias("side_rule"),
            pl.len().alias("n"),
            (pl.col("outcome") == "pt").mean().round(3).alias("pt_rate"),
            (pl.col("outcome") == "sl").mean().round(3).alias("sl_rate"),
            (pl.col("outcome") == "timeout").mean().round(3).alias("timeout_rate"),
            (pl.col("ret") * 1e4).mean().round(1).alias("mean_bp"),
        )

    pl.concat([_summary("follow"), _summary("fade")])
    return


if __name__ == "__main__":
    app.run()
