import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="examples/p02_cusum")


@app.cell
def _():
    from datetime import datetime, time, timedelta, timezone

    import marimo as mo
    import plotly.graph_objects as go
    import polars as pl

    from fxtlab.research import plots
    from fxtlab.research.components.samplers import CusumSampler, cusum_trace
    from fxtlab.research.components.samplers.base import close_times
    from fxtlab.research.core import SymbolKey, preview
    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import LakeSelection, choices
    from fxtlab.apps.research.examples.p02_cusum import PROJECT

    UTC = timezone.utc
    return (
        CusumSampler,
        LakeSelection,
        PROJECT,
        SymbolKey,
        UTC,
        choices,
        close_times,
        cusum_trace,
        datetime,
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
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: the CUSUM sampler

    A **sampler** decides *when* something is worth looking at. Instead of a row every hour, it
    emits an **event** only after price has moved "enough". CUSUM measures "enough" in units of
    recent volatility:

    $$z_t = \frac{{r_t}}{{\sigma_{{t-1}}}}, \qquad
      S^+_t = \max(0,\ S^+_{{t-1}} + z_t), \qquad
      S^-_t = \min(0,\ S^-_{{t-1}} + z_t)$$

    where $r_t$ is the bar's log return and $\sigma_{{t-1}}$ an EWMA volatility through the previous bar.
    When $S^+ > h$ an **up** event fires (when $S^- < -h$, a **down** event), and both sums reset to 0.
    Small back-and-forth moves cancel out; a run of moves the same way adds up.

    ```python
    sampler = CusumSampler(h=3)                                   # sampler/cusum@1
    events  = preview(sampler, bars={{"1HOUR": bars}})            # event_id, symbol, t0, direction, price_t0 (+ ret, z, vol)
    trace   = cusum_trace(close_times(bars, sampler.bar_width), sampler)   # per bar: z, s_up, s_dn, direction
    ```

    `preview` runs the component in memory through the same checks a stored build uses.
    """)
    return


@app.cell
def _(get_lake):
    lake = get_lake()
    return (lake,)


@app.cell
def _(choices, lake, mo):
    _opts = choices(lake, "source", "derived")
    source = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="source")
    return (source,)


@app.cell
def _(choices, lake, mo, source):
    _opts = choices(lake, "market", "derived", source=source.value) if source.value else []
    market = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="market")
    return (market,)


@app.cell
def _(choices, lake, market, mo, source):
    _opts = choices(lake, "symbol", "derived", source=source.value, market=market.value) if market.value else []
    symbol = mo.ui.dropdown(options=_opts, value=_opts[0] if _opts else None, label="symbol", searchable=True)
    return (symbol,)


@app.cell
def _(choices, lake, market, mo, source, symbol):
    _opts = (
        choices(lake, "interval", "derived", source=source.value, market=market.value, symbol=symbol.value)
        if symbol.value else []
    )
    interval = mo.ui.dropdown(
        options=_opts, value="1HOUR" if "1HOUR" in _opts else (_opts[0] if _opts else None), label="bar interval"
    )
    return (interval,)


@app.cell
def _(choices, interval, lake, market, mo, source, symbol):
    _opts = (
        [str(y) for y in choices(lake, "year", "derived", source=source.value, market=market.value,
                                 symbol=symbol.value, interval=interval.value)]
        if interval.value else []
    )
    years = mo.ui.multiselect(options=_opts, value=_opts[-1:], label="year(s)")
    return (years,)


@app.cell
def _(interval, market, mo, source, symbol, years):
    mo.vstack([
        mo.md("### Data"),
        mo.hstack([source, market, symbol], justify="start", gap=2),
        mo.hstack([interval, years], justify="start", gap=2),
    ])
    return


@app.cell
def _(LakeSelection, interval, lake, market, mo, pl, source, symbol, years):
    mo.stop(not (symbol.value and interval.value and years.value), mo.md("_Pick a symbol, interval and year(s)._"))

    sel = LakeSelection(
        layer="derived", source=source.value, market=market.value, symbols=(symbol.value,),
        interval=interval.value, years=tuple(sorted(int(y) for y in years.value)),
    )
    # the sampler only needs bar open time + mid prices
    bars = (
        sel.scan(lake, keys=False)
        .select("time", "mid_open", "mid_high", "mid_low", "mid_close")
        .sort("time")
        .collect()
    )
    active_days = bars["time"].dt.date().n_unique()
    mo.md(f"**{sel.label()}**: {bars.height:,} bars over {active_days} active days, "
          f"{bars['time'].min():%Y-%m-%d} → {bars['time'].max():%Y-%m-%d}")
    return active_days, bars, sel


@app.cell
def _(mo):
    # independent of the data, so changing the selection doesn't reset them
    h = mo.ui.slider(1.0, 6.0, step=0.25, value=3.0, label="threshold h", show_value=True)
    vol_span = mo.ui.slider(6, 120, step=6, value=24, label="vol span (bars)", show_value=True)
    vol_warmup = mo.ui.slider(0, 120, step=6, value=24, label="vol warmup (bars)", show_value=True)
    return h, vol_span, vol_warmup


@app.cell
def _(bars, mo, timedelta):
    # the window's range comes from the data, so it's (re)made with it
    _first, _last = bars["time"].min().date(), bars["time"].max().date()
    window = mo.ui.date_range(
        start=_first, stop=_last, value=(_first, min(_first + timedelta(days=13), _last)), label="plot window"
    )
    return (window,)


@app.cell
def _(h, mo, vol_span, vol_warmup, window):
    mo.vstack([
        mo.md("### CUSUM settings"),
        mo.hstack([h, vol_span, vol_warmup], justify="start", gap=2),
        window,
    ])
    return


@app.cell
def _(CusumSampler, SymbolKey, bars, close_times, cusum_trace, h, interval, market, preview, sel, source,
      vol_span, vol_warmup):
    sampler = CusumSampler(h=h.value, vol_span=vol_span.value, vol_warmup=vol_warmup.value,
                           interval=interval.value)
    _ds = SymbolKey(source=source.value, market=market.value, symbol=sel.symbols[0])
    events = preview(sampler, bars={interval.value: bars}, dataset=_ds)
    trace = cusum_trace(close_times(bars, sampler.bar_width), sampler)
    return events, sampler, trace


@app.cell(hide_code=True)
def _(active_days, events, mo, sampler):
    _up = int((events.frame["direction"] == 1).sum())
    mo.md(f"""
    ## Events

    `{sampler.label()}`: **{len(events):,} events** ({_up:,} up / {len(events) - _up:,} down),
    **{len(events) / max(active_days, 1):.2f} per active day**.

    Top panel: price, with a triangle at each event (at the close of the bar that fired).
    Middle: the two running sums, and the ±h lines they have to cross.
    Bottom: each bar's z. Hover over anything for values.
    """)
    return


@app.cell
def _(UTC, bars, datetime, events, h, plots, sampler, sel, time, timedelta, trace, window):
    _lo = datetime.combine(window.value[0], time(), UTC)
    _hi = datetime.combine(window.value[1], time(), UTC) + timedelta(days=1)
    plots.cusum_figure(bars, trace, events.frame, h.value, price=sampler.price, width=sampler.bar_width,
                       start=_lo, end=_hi, title=f"{sel.symbols[0]} · {sampler.label()}")
    return


@app.cell
def _(events, mo):
    mo.vstack([
        mo.md("**Events table.** Core columns first (shared by every sampler), then CUSUM's extras."),
        mo.ui.table(events.frame, page_size=10, selection=None),
    ])
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Over the whole selection

    Event counts by month, and how the threshold trades frequency against size:
    a higher `h` waits for a bigger cumulative move, so there are fewer events.
    """)
    return


@app.cell
def _(events, go, pl, plots):
    _m = (
        events.frame.group_by(pl.col("t0").dt.truncate("1mo").alias("month"), "direction")
        .len().sort("month")
    )
    _fig = go.Figure()
    for _d, _name, _c in ((1, "up", plots.COLORS["up"]), (-1, "down", plots.COLORS["down"])):
        _s = _m.filter(pl.col("direction") == _d)
        _fig.add_trace(go.Bar(x=_s["month"].to_list(), y=_s["len"].to_list(), name=_name, marker_color=_c))
    _fig.update_layout(template="plotly_white", barmode="stack", height=320, title="events per month",
                       margin=dict(l=60, r=20, t=50, b=30))
    _fig
    return


@app.cell
def _(CusumSampler, active_days, bars, mo, pl, preview, sampler):
    _rows = []
    for _h in (1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0):
        _ev = preview(CusumSampler(h=_h, vol_span=sampler.vol_span, vol_warmup=sampler.vol_warmup,
                                   interval=sampler.interval), bars={sampler.interval: bars}).frame
        _rows.append({
            "h": _h,
            "events": _ev.height,
            "per_active_day": round(_ev.height / max(active_days, 1), 2),
            "median_hours_between": (
                round(_ev["t0"].diff().dt.total_minutes().median() / 60, 1) if _ev.height > 1 else None
            ),
            "median_abs_z_at_fire": round(_ev["z"].abs().median(), 2) if _ev.height else None,
        })
    mo.vstack([mo.md("**Threshold sweep** (other settings as above)"), pl.DataFrame(_rows)])
    return


if __name__ == "__main__":
    app.run()
