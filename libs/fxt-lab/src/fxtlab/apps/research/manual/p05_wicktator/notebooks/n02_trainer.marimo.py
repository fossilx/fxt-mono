import marimo

__generated_with = "0.26.0"
app = marimo.App(width="full", app_title="manual/p05_wicktator: weekly trainer")


@app.cell
def _():
    from datetime import timedelta

    import marimo as mo
    import polars as pl
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    from fxtlake.services import get_lake
    from fxtlab.apps.research.manual.common.bars import load_bars, resample_bars
    from fxtlab.apps.research.manual.common.strength import MAJORS, StrengthConfig, load_closes
    from fxtlab.apps.research.manual.p05_wicktator import PROJECT
    from fxtlab.apps.research.manual.p05_wicktator.calls import index_calls, pair_setups
    from fxtlab.apps.research.manual.p05_wicktator.export import load_export
    from fxtlab.apps.research.manual.p05_wicktator.trainer import (
        BIAS, Journal, candles, his_bias, his_setups, index_levels, score, training_weeks, week_outcome,
    )
    return (BIAS, Journal, MAJORS, timedelta, PROJECT, StrengthConfig, candles, get_lake, go, his_bias, his_setups,
            index_calls, index_levels, load_bars, load_closes, load_export, make_subplots, mo, pair_setups, pl,
            resample_bars, score, training_weeks, week_outcome)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # Weekly trainer: read the indices, then see what happened

    It's Friday 21:00 UTC and the market has closed for the weekend. Read the eight currency
    indices (our own, built from the 28 pairs) and decide which currencies you expect to be
    strong or weak next week. Lock it in, and the week is revealed:

    - what each index actually did (the score: your call × the move, in volatility units),
    - his index calls and pair setups posted that week, and his charts,
    - a running scorecard: you vs him, on the same weeks.

    **His calls aren't the answer key.** p05's tests found no edge in them (README). Price is
    the judge for both of you. A pick of *no view* costs nothing and earns nothing.
    """)
    return


@app.cell
def _(Journal, MAJORS, PROJECT, StrengthConfig, get_lake, index_calls, index_levels, load_closes, load_export,
      mo, pair_setups, training_weeks):
    _paths = PROJECT.paths().data.ensure()
    export_dir = _paths.dir("export")
    msgs = load_export(export_dir)
    setups, calls = pair_setups(msgs), index_calls(msgs)
    weeks = training_weeks(setups, calls)
    lake = get_lake()
    _years = sorted({w.cutoff.year for w in weeks} | {weeks[0].cutoff.year - 1, weeks[-1].end.year})
    with mo.status.spinner(title=f"building the indices for {_years[0]}-{_years[-1]}..."):
        closes = load_closes(lake, StrengthConfig(), _years)
        levels = index_levels(closes)
    journal = Journal(_paths.dir("trainer") / "journal.parquet")
    answered0 = journal.answered()
    ccys = list(MAJORS)
    mo.md(f"{len(weeks)} weeks with calls, {weeks[0].label} to {weeks[-1].label} · "
          f"{len(answered0)} answered so far")
    return answered0, calls, ccys, closes, export_dir, journal, lake, levels, msgs, setups, weeks


@app.cell
def _(answered0, mo, setups, weeks):
    _labels = {f"{w.label}{'  ✓' if w.key in answered0 else ''}": k for k, w in enumerate(weeks)}
    _first = next((lab for lab, k in _labels.items() if weeks[k].key not in answered0), next(iter(_labels)))
    week_pick = mo.ui.dropdown(options=_labels, value=_first, label="week")
    lookback = mo.ui.slider(4, 52, value=16, step=4, label="look back (weeks)", show_value=True)
    tf = mo.ui.dropdown(options={"daily": "1d", "4-hour": "4h"}, value="daily", label="candles")
    pair = mo.ui.dropdown(options=["(none)", *sorted(setups["symbol"].unique().to_list())], value="(none)",
                          label="also chart a pair")
    mo.hstack([week_pick, lookback, tf, pair], justify="start", gap=2)
    return lookback, pair, tf, week_pick


@app.cell
def _(week_pick, weeks):
    week = weeks[week_pick.value]
    return (week,)


@app.cell
def _(candles, ccys, go, levels, lookback, make_subplots, mo, tf, timedelta, week):
    _since = week.cutoff - timedelta(weeks=lookback.value)
    fig_idx = make_subplots(rows=2, cols=4, subplot_titles=ccys, horizontal_spacing=0.03, vertical_spacing=0.12)
    for _k, _c in enumerate(ccys):
        _cd = candles(levels, _c, tf.value, since=_since, until=week.cutoff)
        _base = _cd["open"][0] if _cd.height else 100.0
        fig_idx.add_trace(go.Candlestick(x=_cd["time"], open=_cd["open"] / _base * 100, high=_cd["high"] / _base * 100,
                                         low=_cd["low"] / _base * 100, close=_cd["close"] / _base * 100, name=_c,
                                         showlegend=False), row=_k // 4 + 1, col=_k % 4 + 1)
    fig_idx.update_xaxes(rangeslider_visible=False)
    fig_idx.update_layout(height=620, margin={"l": 20, "r": 20, "t": 40, "b": 20},
                          title=f"currency indices up to {week.cutoff:%a %Y-%m-%d %H:%M} UTC (100 = start of the view)")
    mo.vstack([mo.md(f"## {week.label}: what do you see?"), fig_idx])
    return


@app.cell
def _(go, lake, load_bars, lookback, mo, pair, resample_bars, tf, timedelta, week):
    mo.stop(pair.value == "(none)")
    _bars = load_bars(lake, pair.value, "1HOUR", sorted({week.cutoff.year - 1, week.cutoff.year}))
    _bars = _bars.filter((_bars["time"] >= week.cutoff - timedelta(weeks=lookback.value))
                         & (_bars["time"].dt.offset_by("1h") <= week.cutoff))
    _cd = resample_bars(_bars, tf.value, offset="-2h")
    _f = go.Figure(go.Candlestick(x=_cd["time"], open=_cd["open"], high=_cd["high"], low=_cd["low"], close=_cd["close"]))
    _f.update_layout(height=380, xaxis_rangeslider_visible=False, margin={"l": 20, "r": 20, "t": 40, "b": 20},
                     title=f"{pair.value} up to the cutoff")
    _f
    return


@app.cell
def _(BIAS, ccys, mo, week):
    _opts = {v: k for k, v in BIAS.items()}
    _picks = {c: mo.ui.radio(options=_opts, value="no view", inline=True) for c in ccys}
    _rows = "\n".join(f"| **{c}** | {{{c}}} |" for c in ccys)
    picks_form = (
        mo.md(f"### Your bias for {week.label}\n\n| | |\n|---|---|\n{_rows}\n\n{{note}}")
        .batch(**_picks, note=mo.ui.text_area(placeholder="why (optional): levels, patterns, what you'd wait for",
                                              full_width=True))
        .form(submit_button_label="Lock in and reveal the week", bordered=True)
    )
    picks_form
    return (picks_form,)


@app.cell
def _(calls, ccys, his_bias, his_setups, journal, levels, mo, picks_form, score, setups, week, week_outcome):
    mo.stop(picks_form.value is None, mo.md("_Lock in your bias to reveal the week._"))
    _v = dict(picks_form.value)
    note = _v.pop("note", "") or ""
    picks = {c: int(_v.get(c, 0)) for c in ccys}
    outcome = week_outcome(levels, week)
    his = his_bias(calls, week)
    scored = score(picks, his, outcome)
    journal.record(week, scored, note)
    week_setups = his_setups(setups, week)
    return his, scored, week_setups


@app.cell
def _(BIAS, mo, pl, scored, week, week_setups):
    def _b(v):
        return "" if v is None else BIAS[int(v)]
    _tbl = scored.with_columns(
        pl.col("you").map_elements(_b, return_dtype=pl.String), pl.col("him").map_elements(_b, return_dtype=pl.String),
        pl.col("move_bp").round(0), pl.col("z").round(2), pl.col("you_z").round(2), pl.col("him_z").round(2))
    _you = scored.filter(pl.col("you_z").is_not_null())
    _him = scored.filter(pl.col("him_z").is_not_null())

    def _line(name, d, col):
        if d.height == 0:
            return f"{name}: no calls"
        return f"{name}: {int(d[col + '_hit'].sum())}/{d.height} right, {d[col + '_z'].sum():+.2f} z"
    _st = week_setups.with_columns(pl.col("side").replace_strict({1: "long", -1: "short"}, return_dtype=pl.String))
    mo.vstack([
        mo.md(f"## {week.label}: revealed\n\n{_line('You', _you, 'you')} · {_line('Him', _him, 'him')}"),
        mo.ui.table(_tbl, selection=None, page_size=8),
        mo.md(f"**His pair setups posted this week** ({_st.height})"),
        mo.ui.table(_st.select("time", "symbol", "side"), selection=None, page_size=10) if _st.height
        else mo.md("_none_"),
    ])
    return


@app.cell
def _(ccys, go, levels, mo, pl, scored, timedelta, week):
    _w = levels.filter((pl.col("close_time") >= week.cutoff - timedelta(days=7)) & (pl.col("close_time") <= week.end))
    _ref = _w.filter(pl.col("close_time") <= week.cutoff).tail(1)
    _f = go.Figure()
    for _c in ccys:
        if _ref.height:
            _f.add_trace(go.Scatter(x=_w["close_time"], y=(_w[_c] / _ref[_c][0] - 1) * 1e4, name=_c, mode="lines"))
    _f.add_vline(x=week.cutoff, line_dash="dash")
    _f.update_layout(height=420, yaxis_title="bp from the cutoff", margin={"l": 20, "r": 20, "t": 40, "b": 20},
                     title="the week before (left of the line) and the week you called (right)")
    _ = scored
    _f
    return


@app.cell
def _(export_dir, mo, msgs, pl, scored, week):
    _media_dir = export_dir / "media"
    _w = msgs.filter((pl.col("time") >= week.cutoff) & (pl.col("time") < week.end) & (pl.col("media").list.len() > 0))
    _items = []
    for _t, _text, _media in _w.select("time", "text", "media").iter_rows():
        for _m in _media:
            _p = _media_dir / _m
            if _p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and _p.exists():
                _items.append(mo.vstack([mo.md(f"`{_t:%a %d %H:%M}` {(_text or '')[:140]}"), mo.image(src=_p, width=420)]))
    _ = scored
    if not _media_dir.exists():
        _out = mo.md("_His charts: run `import --media` to copy the export's images._")
    elif not _items:
        _out = mo.md("_No charts posted this week._")
    else:
        _out = mo.vstack([mo.md(f"### His charts this week ({len(_items)}, first 24)"),
                          mo.hstack(_items[:24], wrap=True, justify="start", gap=1)])
    _out
    return


@app.cell
def _(journal, mo, pl, scored):
    _ = scored
    _sc = journal.scorecard()
    mo.stop(_sc.height == 0)
    mo.vstack([mo.md("## Scorecard (every week you've answered)"),
               mo.ui.table(_sc.with_columns(pl.col("hit_rate").round(3), pl.col("mean_z").round(3),
                                            pl.col("agreement").round(3)), selection=None)])
    return


if __name__ == "__main__":
    app.run()
