import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="manual/p03_abc_patterns")


@app.cell
def _():
    import marimo as mo
    import numpy as np
    import plotly.graph_objects as go
    import polars as pl

    from fxtlake.services import get_lake
    from fxtlab.apps.research.examples.common.lake import choices
    from fxtlab.apps.research.manual.common.bars import atr, load_bars
    from fxtlab.apps.research.manual.common.outcomes import forward_moves, random_like
    from fxtlab.apps.research.manual.common.pivots import zigzag
    from fxtlab.apps.research.manual.p03_abc_patterns import PROJECT
    from fxtlab.apps.research.manual.p03_abc_patterns.abc import AbcRules, find_abc
    return (AbcRules, PROJECT, atr, choices, find_abc, forward_moves, get_lake, go, load_bars, mo, np, pl,
            random_like, zigzag)


@app.cell(hide_code=True)
def _(PROJECT, mo):
    mo.md(rf"""
    # {PROJECT.key}: A-B-C corrections

    Four consecutive zigzag pivots p0 → p1 → p2 → p3 make legs A, B, C. A basic zigzag correction:
    B retraces part of A (38.2–88.6%), C is 61.8–161.8% of A and ends beyond A. A **down** ABC
    (A and C down) is a correction in an uptrend, so the expectation after it is **up**.

    The pattern is complete at p3 but only *known* at p3's confirmation, when price has already
    reversed by the zigzag threshold. Every outcome below starts at the confirmation.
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
    years = mo.ui.multiselect(options=_opts, value=_opts[-3:], label="year(s)")
    return (years,)


@app.cell
def _(mo):
    thr_atr = mo.ui.slider(1.0, 12.0, step=0.5, value=4.0, label="zigzag ATR multiple", show_value=True)
    horizon = mo.ui.slider(6, 480, step=6, value=48, label="horizon (bars)", show_value=True)
    min_score = mo.ui.slider(0.0, 0.9, step=0.05, value=0.0, label="min score", show_value=True)
    c_beyond = mo.ui.checkbox(value=True, label="C must end beyond A")
    return c_beyond, horizon, min_score, thr_atr


@app.cell
def _(c_beyond, horizon, interval, min_score, mo, symbol, thr_atr, years):
    mo.vstack([
        mo.md("### Data and settings"),
        mo.hstack([symbol, interval, years], justify="start", gap=2),
        mo.hstack([thr_atr, horizon, min_score, c_beyond], justify="start", gap=2),
    ])
    return


@app.cell
def _(atr, interval, lake, load_bars, mo, symbol, years):
    mo.stop(not (symbol.value and interval.value and years.value), mo.md("_Pick a symbol, interval and year(s)._"))
    bars = load_bars(lake, symbol.value, interval.value, [int(y) for y in years.value])
    a = atr(bars, span=14)
    mo.md(f"**{symbol.value} {interval.value}**: {bars.height:,} bars")
    return a, bars


@app.cell
def _(AbcRules, bars, c_beyond, find_abc, min_score, pl, thr_atr, zigzag):
    piv = zigzag(bars, atr_mult=thr_atr.value)
    abc = find_abc(piv, AbcRules(c_beyond_a=c_beyond.value)).filter(pl.col("score") >= min_score.value)
    return abc, piv


@app.cell
def _(abc, mo, piv):
    mo.vstack([
        mo.md(f"**{piv.height:,} pivots → {abc.height} A-B-C patterns** "
              f"({int((abc['direction'] == -1).sum())} down, {int((abc['direction'] == 1).sum())} up)"),
        mo.ui.table(abc.sort("score", descending=True), page_size=10, selection="single"),
    ])
    return


@app.cell
def _(abc, mo):
    pick = mo.ui.slider(0, max(abc.height - 1, 0), step=1, value=0, label="pattern # (by time)", show_value=True)
    pick
    return (pick,)


@app.cell
def _(abc, bars, go, mo, pick):
    mo.stop(abc.is_empty(), mo.md("_No patterns with these settings._"))
    _p = abc.row(pick.value, named=True)
    _lo, _hi = max(0, _p["p0_idx"] - 60), min(bars.height, _p["confirm_idx"] + 120)
    _b = bars.slice(_lo, _hi - _lo)
    _t = bars["time"]
    _fig = go.Figure()
    _fig.add_trace(go.Candlestick(x=_b["time"], open=_b["open"], high=_b["high"], low=_b["low"], close=_b["close"],
                                  name="bars", showlegend=False))
    _xs = [_t[_p[f"p{i}_idx"]] for i in range(4)]
    _ys = [_p[f"p{i}"] for i in range(4)]
    _fig.add_trace(go.Scatter(x=_xs, y=_ys, mode="lines+markers+text", text=["0", "A", "B", "C"],
                              textposition="top center", line={"color": "#1f77b4", "width": 2}, name="ABC"))
    _fig.add_vline(x=_t[_p["confirm_idx"]], line_dash="dot", line_color="#d62728")
    _fig.update_layout(template="plotly_white", height=460, xaxis_rangeslider_visible=False,
                       margin={"l": 60, "r": 20, "t": 50, "b": 30},
                       title=f"B = {_p['b_ratio']:.2f} A · C = {_p['c_ratio']:.2f} A · score {_p['score']:.2f} "
                             f"· red dotted: confirmed")
    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## After the pattern: better than any swing?

    Forward move over `horizon` bars from each confirmation, in the expected direction (up after a
    down ABC), in ATR units at entry. Controls: the same from **every** confirmed pivot (long after
    swing lows, short after swing highs), and from random bars with the same side mix. No costs.
    """)
    return


@app.cell
def _(a, abc, bars, forward_moves, horizon, pl, piv, random_like):
    _abc = forward_moves(bars, abc["confirm_idx"].to_list(), (-abc["direction"]).to_list(), horizon.value, a)
    _piv = forward_moves(bars, piv["confirm_idx"].to_list(), (-piv["kind"]).to_list(), horizon.value, a)
    _ri, _rs = random_like(bars.height, abc["confirm_idx"].to_list(), (-abc["direction"]).to_list())
    _rnd = forward_moves(bars, _ri.tolist(), _rs.tolist(), horizon.value, a)
    outcomes = pl.concat([
        _abc.with_columns(pl.lit("abc").alias("set"), pl.Series("score", abc["score"])),
        _piv.with_columns(pl.lit("all pivots").alias("set"), pl.lit(None, dtype=pl.Float64).alias("score")),
        _rnd.with_columns(pl.lit("random").alias("set"), pl.lit(None, dtype=pl.Float64).alias("score")),
    ]).drop_nulls("ret")
    return (outcomes,)


@app.cell
def _(mo, outcomes, pl):
    _s = outcomes.group_by("set").agg(
        pl.len().alias("n"),
        pl.col("ret").mean().round(3).alias("mean_ret_atr"),
        (pl.col("ret") > 0).mean().round(3).alias("win_rate"),
        pl.col("mfe").median().round(2).alias("median_mfe"),
        pl.col("mae").median().round(2).alias("median_mae"),
    ).sort("set")
    _q = (
        outcomes.filter(pl.col("set") == "abc")
        .with_columns(((pl.col("score").rank("ordinal") - 1) * 3 // pl.len()).alias("score_tercile"))  # 0 low .. 2 high
        .group_by("score_tercile").agg(pl.len().alias("n"), pl.col("ret").mean().round(3).alias("mean_ret_atr"),
                                      (pl.col("ret") > 0).mean().round(3).alias("win_rate"))
        .sort("score_tercile")
    )
    mo.vstack([mo.md("**ABC vs controls**"), _s, mo.md("**ABC by score tercile**"), _q])
    return


if __name__ == "__main__":
    app.run()
