#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual_studies/p01_breakouts: plotly figures

Each takes a table from the study (BreakoutStudy fields) and returns a go.Figure.

    coverage(frame)                              events per year and symbol
    event_day(bars, frame, cfg, date)            one day up close: the pre window, the box, t0, the post window
    mean_paths(study, w, symbol)                 average path in pips around t0, split by pre direction
    conditional_heatmap(cond, symbol, w)         continuation rate by (direction, strength) x horizon
    persistence_heatmap(pers, symbol)            Spearman(pre ret_w, fwd_h) and leg-to-leg correlations
    hit_curves(frame, cfg, symbol)               P(+-X pips touched by minute m)
    excursions(frame, h, symbol)                 MFE vs MAE per day
    box_breaks(frame, symbol)                    when the box breaks and what happens after
    tests_overview(tests, fdr)                   every hypothesis: effect vs -log10 p, coloured by verdict
    p_histogram(tests, placebo)                  p-values of the real run vs a shuffled-date placebo run
    yearly(by_year_table)                        a strategy's mean pips per year, gross and net
    model_auc(model)                             walk-forward AUC per year, own vs own + cross features
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from datetime import date as Date
from datetime import timedelta

import numpy as np
import plotly.graph_objects as go
import polars as pl
from plotly.subplots import make_subplots

from .config import BreakoutConfig

__all__ = [
    "SERIES", "VERDICT_COLORS", "coverage", "event_day", "mean_paths", "conditional_heatmap",
    "persistence_heatmap", "hit_curves", "excursions", "box_breaks", "tests_overview", "p_histogram",
    "yearly", "model_auc",
]

#: categorical slots, in fixed order (validated reference palette)
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
GRAY = "#8a8a8a"
#: blue <-> gray <-> red diverging scale
DIVERGING = [[0.0, "#ec4647"], [0.5, "#efefef"], [1.0, "#257de0"]]
VERDICT_COLORS = {"confirmed": "#0aac23", "holds direction": "#fbb315", "fails holdout": "#f18a59",
                  "not significant": "#b4b4b4", "too few": "#dddddd"}
UP, DOWN = SERIES[0], SERIES[1]


def _layout(fig: go.Figure, title: str | None = None, **kw) -> go.Figure:
    fig.update_layout(template="plotly_white", title=title, margin={"l": 60, "r": 20, "t": 70 if title else 20, "b": 40},
                      legend={"orientation": "v", "yanchor": "top", "y": 1, "x": 1.02}, **kw)
    return fig


def _pick(df: pl.DataFrame, symbol: str | None, split: str | None) -> pl.DataFrame:
    if symbol is not None and "symbol" in df.columns:
        df = df.filter(pl.col("symbol") == symbol)
    if split is not None and "split" in df.columns:
        df = df.filter(pl.col("split") == split)
    return df


#!================================================================================(80)
#! data + single days
#!--------------------------------------------------------------------------------(80)
def coverage(frame: pl.DataFrame) -> go.Figure:
    c = frame.group_by("symbol", "year").len().sort("symbol", "year")
    fig = go.Figure()
    for i, sym in enumerate(c["symbol"].unique(maintain_order=True)):
        g = c.filter(pl.col("symbol") == sym)
        fig.add_bar(x=g["year"], y=g["len"], name=sym, marker_color=SERIES[i % len(SERIES)],
                    hovertemplate=f"{sym} %{{x}}: %{{y}} events<extra></extra>")
    return _layout(fig, "Events per year", yaxis_title="events", barmode="group", bargap=0.3)


def event_day(bars: pl.DataFrame, frame: pl.DataFrame, cfg: BreakoutConfig, day: Date | str,
              symbol: str | None = None) -> go.Figure:
    """ Candles from t0 - max(pre_windows) to t0 + max(horizons), with the box and t0 marked. """
    symbol = symbol or cfg.symbols[0]
    day = Date.fromisoformat(day) if isinstance(day, str) else day
    row = frame.filter((pl.col("symbol") == symbol) & (pl.col("date") == day))
    if row.is_empty():
        raise ValueError(f"no event for {symbol} on {day}")
    r = row.row(0, named=True)
    t0 = r["t0"]
    lo_t, hi_t = t0 - timedelta(minutes=max(cfg.pre_windows)), t0 + timedelta(minutes=cfg.max_horizon)
    b = bars.filter(pl.col("time").is_between(lo_t, hi_t, closed="left"))
    fig = go.Figure(go.Candlestick(x=b["time"], open=b["open"], high=b["high"], low=b["low"], close=b["close"],
                                   name=symbol, increasing_line_color=UP, decreasing_line_color=DOWN))
    fig.add_shape(type="rect", x0=t0 - timedelta(minutes=cfg.box_minutes), x1=hi_t, y0=r["box_lo"], y1=r["box_hi"],
                  line={"width": 1, "color": GRAY, "dash": "dot"}, fillcolor="rgba(138,138,138,0.08)")
    fig.add_vline(x=t0, line={"color": GRAY, "width": 1})
    fig.add_annotation(x=t0, y=1, yref="paper", text=f"t0 {cfg.open_time.name}", showarrow=False, yanchor="bottom")
    pip = r["pip"]
    for x in cfg.hit_pips[:2]:
        for s in (1, -1):
            fig.add_hline(y=r["entry"] + s * x * pip, line={"color": GRAY, "width": 0.5, "dash": "dash"},
                          annotation_text=f"{s * x:+g}p", annotation_position="right")
    side = {1: "up", -1: "down", 0: "none"}[r["brk_side"]]
    return _layout(fig, f"{symbol} {day} · box {r['box_pips']:.0f} pips · break {side} · "
                        f"fwd{cfg.model_horizon} {r[f'fwd_{cfg.model_horizon}_pips']:+.0f} pips",
                   xaxis_rangeslider_visible=False, yaxis_title="mid", showlegend=False)


#!================================================================================(80)
#! paths + conditional probabilities
#!--------------------------------------------------------------------------------(80)
def mean_paths(study, w: int, symbol: str | None = None, split: str | None = "train") -> go.Figure:
    """ Mean price path (pips from entry) for days whose pre_w return was up vs down, with an IQR band. """
    ev, fr = study.events, study.frame
    if ev.paths is None:
        raise ValueError("paths were not kept (cfg.keep_paths=False)")
    symbol = symbol or study.cfg.symbols[0]
    mask = (fr["symbol"] == symbol).to_numpy()
    if split:
        mask &= (fr["split"] == split).to_numpy()
    d = fr[f"dir_{w}"].to_numpy()
    x = ev.offsets
    fig = go.Figure()
    for sgn, name, color in ((1, f"pre{w} up", UP), (-1, f"pre{w} down", DOWN)):
        P = ev.paths[mask & (d == sgn)]
        if not len(P):
            continue
        q25, q75 = np.nanpercentile(P, 25, axis=0), np.nanpercentile(P, 75, axis=0)
        fig.add_scatter(x=np.r_[x, x[::-1]], y=np.r_[q75, q25[::-1]], fill="toself", line={"width": 0},
                        fillcolor=color, opacity=0.12, hoverinfo="skip", showlegend=False, legendgroup=name)
        fig.add_scatter(x=x, y=np.nanmean(P, axis=0), name=f"{name} (n={len(P)})", line={"color": color, "width": 2},
                        legendgroup=name, hovertemplate="minute %{x}: %{y:.1f} pips<extra>" + name + "</extra>")
    fig.add_vline(x=0, line={"color": GRAY, "width": 1})
    fig.add_hline(y=0, line={"color": GRAY, "width": 0.5})
    return _layout(fig, f"{symbol}: mean path around t0 by pre{w} direction ({split or 'all years'}; band = IQR)",
                   xaxis_title="minutes from t0", yaxis_title="pips from entry", hovermode="x unified")


def conditional_heatmap(cond: pl.DataFrame, symbol: str, w: int, split: str = "train") -> go.Figure:
    """ Continuation rate P(sign(fwd_h) == pre direction): rows = direction x strength, cols = horizon. """
    g = _pick(cond, symbol, split).filter(pl.col("w") == w).sort("dir", "str", "h", descending=[True, False, False])
    g = g.with_columns(pl.format("{} · str {}", pl.when(pl.col("dir") > 0).then(pl.lit("up")).otherwise(pl.lit("down")),
                                 pl.when(pl.col("str") == 0).then(pl.lit("all")).otherwise(pl.col("str").cast(pl.String)))
                       .alias("row"))
    rows = g["row"].unique(maintain_order=True).to_list()
    hs = sorted(g["h"].unique().to_list())
    z = np.full((len(rows), len(hs)), np.nan)
    text = [["" for _ in hs] for _ in rows]
    hover = [["" for _ in hs] for _ in rows]
    for r in g.iter_rows(named=True):
        i, j = rows.index(r["row"]), hs.index(r["h"])
        z[i, j] = r["p_cont"]
        lo, hi = (r["lo"], r["hi"]) if r["dir"] > 0 else (1 - r["hi"], 1 - r["lo"])
        text[i][j] = f"{r['p_cont']:.0%}" if r["n"] else ""
        hover[i][j] = f"{r['row']}, h={r['h']}<br>continuation {r['p_cont']:.1%} [{lo:.1%}, {hi:.1%}]<br>n={r['n']}"
    fig = go.Figure(go.Heatmap(z=z, x=[f"{h}m" for h in hs], y=rows, text=text, texttemplate="%{text}",
                               customdata=hover, hovertemplate="%{customdata}<extra></extra>",
                               colorscale=DIVERGING, zmid=0.5, zmin=0.35, zmax=0.65, xgap=2, ygap=2,
                               colorbar={"title": "P(cont.)", "tickformat": ".0%"}))
    fig.update_yaxes(autorange="reversed")
    return _layout(fig, f"{symbol}: P(move continues pre{w} direction) · {split} · str 1 = smallest |pre move|",
                   xaxis_title="horizon after t0")


def persistence_heatmap(pers: pl.DataFrame, symbol: str, split: str = "train") -> go.Figure:
    g = _pick(pers, symbol, split)
    pre, leg = g.filter(pl.col("kind") == "pre"), g.filter(pl.col("kind") == "leg")
    ws, hs = sorted((-pre["a"]).unique().to_list()), sorted(pre["b"].unique().to_list())
    z = np.full((len(ws), len(hs)), np.nan)
    for r in pre.iter_rows(named=True):
        z[ws.index(-r["a"]), hs.index(r["b"])] = r["rho"]
    fig = make_subplots(rows=1, cols=2, column_widths=[0.6, 0.4], horizontal_spacing=0.2,
                        subplot_titles=("pre-window return vs forward return", "first leg vs next leg"))
    fig.add_trace(go.Heatmap(z=z, x=[f"{h}m" for h in hs], y=[f"pre {w}m" for w in ws], colorscale=DIVERGING,
                             zmid=0, zmin=-0.2, zmax=0.2, texttemplate="%{z:.2f}", xgap=2, ygap=2,
                             colorbar={"title": "rho", "x": 0.48, "thickness": 14}, hovertemplate="%{y} vs %{x}: rho %{z:.3f}<extra></extra>"),
                  1, 1)
    lab = [f"{a}->{b}" for a, b in zip(leg["a"], leg["b"])]
    fig.add_bar(x=lab, y=leg["rho"], marker_color=[UP if v >= 0 else DOWN for v in leg["rho"].fill_null(0)],
                hovertemplate="rho(fwd%{x}): %{y:.3f}<extra></extra>", showlegend=False, row=1, col=2)
    fig.update_yaxes(title_text="Spearman rho", row=1, col=2)
    return _layout(fig, f"{symbol}: persistence ({split})")


#!================================================================================(80)
#! speed, excursions, boxes
#!--------------------------------------------------------------------------------(80)
def hit_curves(frame: pl.DataFrame, cfg: BreakoutConfig, symbol: str | None = None, split: str | None = "train") -> go.Figure:
    """ Share of days on which +X (solid) / -X (dotted) pips were touched by minute m. """
    g = _pick(frame, symbol or cfg.symbols[0], split)
    m = np.arange(1, cfg.max_horizon + 1)
    fig = go.Figure()
    for i, x in enumerate(cfg.hit_pips):
        color = SERIES[i % len(SERIES)]
        for k, dash, word in (("up", "solid", "+"), ("dn", "dot", "-")):
            t = g[f"{k}_{x:g}_min"].fill_null(np.inf).to_numpy()
            y = (t[None, :] <= m[:, None]).mean(axis=1) if len(t) else m * np.nan
            fig.add_scatter(x=m, y=y, name=f"{word}{x:g} pips", line={"color": color, "dash": dash, "width": 2},
                            legendgroup=f"{x:g}", hovertemplate=f"{word}{x:g}p by %{{x}}m: %{{y:.0%}}<extra></extra>")
    return _layout(fig, f"{symbol or cfg.symbols[0]}: share of days that touched ±X pips by minute m ({split or 'all'})",
                   xaxis_title="minutes from t0", yaxis_title="share of days", yaxis_tickformat=".0%", hovermode="x unified")


def excursions(frame: pl.DataFrame, h: int, symbol: str, split: str | None = None) -> go.Figure:
    g = _pick(frame, symbol, split)
    fig = go.Figure()
    for i, yr in enumerate(sorted(g["year"].unique().to_list())):
        y = g.filter(pl.col("year") == yr)
        fig.add_scattergl(x=-y[f"mae_{h}"], y=y[f"mfe_{h}"], mode="markers", name=str(yr),
                          marker={"size": 8, "opacity": 0.5, "color": SERIES[i % len(SERIES)],
                                  "line": {"width": 1, "color": "white"}},
                          customdata=y.select(pl.col("date").cast(pl.String)).to_numpy(),
                          hovertemplate="%{customdata[0]}<br>MFE %{y:.0f} · MAE %{x:.0f} pips<extra></extra>")
    mx = float(np.nanmax(np.r_[g[f"mfe_{h}"].to_numpy(), -g[f"mae_{h}"].to_numpy(), 1.0]))
    fig.add_scatter(x=[0, mx], y=[0, mx], mode="lines", line={"color": GRAY, "dash": "dash", "width": 1},
                    showlegend=False, hoverinfo="skip")
    return _layout(fig, f"{symbol}: up and down excursion within {h} min of t0 (above the line = up side bigger)",
                   xaxis_title="max adverse (down) move, pips", yaxis_title="max favourable (up) move, pips")


def box_breaks(frame: pl.DataFrame, symbol: str, split: str | None = None) -> go.Figure:
    g = _pick(frame, symbol, split).filter(pl.col("brk_side") != 0)
    fig = make_subplots(rows=1, cols=2, subplot_titles=("minutes from t0 to the break", "pips beyond the break level at t0+H"))
    for s, name, color in ((1, "broke up", UP), (-1, "broke down", DOWN)):
        b = g.filter(pl.col("brk_side") == s)
        fig.add_histogram(x=b["brk_min"], name=f"{name} (n={b.height})", marker_color=color, opacity=0.75,
                          legendgroup=name, nbinsx=48, row=1, col=1)
        fig.add_box(y=b["brk_follow_pips"], name=name, marker_color=color, legendgroup=name, showlegend=False,
                    boxmean=True, row=1, col=2)
    fig.add_hline(y=0, line={"color": GRAY, "width": 1}, row=1, col=2)
    return _layout(fig, f"{symbol}: box breaks ({split or 'all years'})", barmode="overlay")


#!================================================================================(80)
#! the tests
#!--------------------------------------------------------------------------------(80)
def tests_overview(tests: pl.DataFrame, fdr: float = 0.10) -> go.Figure:
    """ One dot per hypothesis and symbol. Effect units differ by family, so each family gets a column. """
    fams = tests["family"].unique(maintain_order=True).to_list()
    fig = make_subplots(rows=1, cols=len(fams), subplot_titles=fams, shared_yaxes=True, horizontal_spacing=0.03)
    seen = set()
    for j, fam in enumerate(fams, start=1):
        f = tests.filter(pl.col("family") == fam)
        for verdict, color in VERDICT_COLORS.items():
            v = f.filter(pl.col("verdict") == verdict)
            if v.is_empty():
                continue
            fig.add_scatter(x=v["effect_train"], y=-np.log10(v["p_train"].fill_null(1.0).to_numpy()), mode="markers",
                            name=verdict, legendgroup=verdict, showlegend=verdict not in seen,
                            marker={"color": color, "size": 9, "line": {"width": 1, "color": "white"}},
                            customdata=v.select("symbol", "label", "q_train", "effect_test").to_numpy(),
                            hovertemplate="%{customdata[0]} %{customdata[1]}<br>effect %{x:.3g} · q %{customdata[2]:.3g}"
                                          "<br>holdout effect %{customdata[3]:.3g}<extra></extra>", row=1, col=j)
            seen.add(verdict)
        fig.add_vline(x=0, line={"color": GRAY, "width": 0.5}, row=1, col=j)
    passed = tests.filter(pl.col("q_train") <= fdr)
    if passed.height:
        fig.add_hline(y=-np.log10(passed["p_train"].max()), line={"color": GRAY, "dash": "dash", "width": 1},
                      annotation_text=f"BH q ≤ {fdr}", annotation_position="top left")
    fig.update_yaxes(title_text="-log10 p (train, shuffled-date null)", col=1)
    return _layout(fig, "Every hypothesis: training effect vs evidence", height=420)


def p_histogram(tests: pl.DataFrame, placebo: pl.DataFrame | None = None, bins: int = 20) -> go.Figure:
    """ Under no effect p-values are uniform: a pile-up near 0 that the placebo doesn't have is signal. """
    fig = go.Figure()
    fig.add_histogram(x=tests["p_train"], name="real dates", marker_color=UP, opacity=0.75,
                      xbins={"start": 0, "end": 1, "size": 1 / bins})
    if placebo is not None:
        fig.add_histogram(x=placebo["p_train"], name="shuffled dates (placebo)", marker_color=GRAY, opacity=0.6,
                          xbins={"start": 0, "end": 1, "size": 1 / bins})
    fig.add_hline(y=tests.height / bins, line={"color": GRAY, "dash": "dash", "width": 1},
                  annotation_text="uniform", annotation_position="top right")
    return _layout(fig, "Training p-values: real vs placebo", barmode="overlay", xaxis_title="p", yaxis_title="tests")


def yearly(by_year: pl.DataFrame, title: str = "Per year") -> go.Figure:
    fig = go.Figure()
    for i, sym in enumerate(by_year["symbol"].unique(maintain_order=True)):
        g = by_year.filter(pl.col("symbol") == sym)
        color = SERIES[i % len(SERIES)]
        fig.add_bar(x=g["year"], y=g["mean_gross"], name=f"{sym} gross", marker_color=color,
                    marker_pattern_shape=["" if s == "train" else "/" for s in g["split"]],
                    customdata=g.select("n", "hit", "split").to_numpy(),
                    hovertemplate="%{x} (%{customdata[2]}): %{y:+.2f} pips gross<br>n %{customdata[0]}, "
                                  "hit %{customdata[1]:.0%}<extra>" + sym + "</extra>")
        fig.add_scatter(x=g["year"], y=g["mean_net"], name=f"{sym} net of spread", mode="markers",
                        marker={"symbol": "line-ew-open", "size": 22, "color": color, "line": {"width": 3}},
                        hovertemplate="%{x}: %{y:+.2f} pips net<extra>" + sym + "</extra>")
    fig.add_hline(y=0, line={"color": GRAY, "width": 1})
    return _layout(fig, title + " (hatched = holdout years)", yaxis_title="mean pips per trade", barmode="group")


def model_auc(model) -> go.Figure:
    f = model.folds
    fig = go.Figure()
    if f.is_empty():
        return _layout(fig, "Walk-forward AUC: not enough years for a fold")
    for i, (sym, feats) in enumerate(f.select("symbol", "features").unique(maintain_order=True).iter_rows()):
        g = f.filter((pl.col("symbol") == sym) & (pl.col("features") == feats)).sort("year")
        fig.add_scatter(x=g["year"], y=g["auc"], name=f"{sym} {feats}", mode="lines+markers",
                        line={"color": SERIES[i % len(SERIES)], "width": 2}, marker={"size": 8},
                        customdata=g.select("n", "split").to_numpy(),
                        hovertemplate="%{x} (%{customdata[1]}): AUC %{y:.3f}, n %{customdata[0]}<extra></extra>")
    s = model.summary
    if s.height:
        fig.add_hline(y=float(s["null_p95"].mean()), line={"color": GRAY, "dash": "dot", "width": 1},
                      annotation_text="shuffled-label 95th pct", annotation_position="top left")
    fig.add_hline(y=0.5, line={"color": GRAY, "width": 1})
    return _layout(fig, "Walk-forward AUC per test year (0.5 = coin flip)", yaxis_title="AUC", xaxis_dtick=1)


#!================================================================================(80)
#! time-of-day scan (scan.py)
#!--------------------------------------------------------------------------------(80)
SEQUENTIAL = [[0.0, "#f4f8fe"], [0.5, "#6aabf1"], [1.0, "#0e3d7e"]]
_WD_ORDER = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _slot_axis(fig: go.Figure, labels: list[str], every: int = 4) -> None:
    fig.update_xaxes(tickmode="array", tickvals=labels[::every], ticktext=labels[::every], tickangle=-45)


def activity_profile(slots: pl.DataFrame, value: str = "range_atr_med", split: str = "train",
                     title: str | None = None) -> go.Figure:
    """ One line per symbol across the day (all weekdays): e.g. median post range / ATR, expansion, p_big. """
    g = slots.filter((pl.col("weekday") == "all") & (pl.col("split") == split)).sort("slot")
    fig = go.Figure()
    labels = g["slot_label"].unique(maintain_order=True).to_list()
    for i, sym in enumerate(g["symbol"].unique(maintain_order=True)):
        s = g.filter(pl.col("symbol") == sym)
        fig.add_scatter(x=s["slot_label"], y=s[value], name=sym, mode="lines+markers",
                        line={"color": SERIES[i % len(SERIES)], "width": 2}, marker={"size": 5},
                        customdata=s.select("n", "range_med").to_numpy(),
                        hovertemplate="%{x}: %{y:.3g}<br>n %{customdata[0]}, median range %{customdata[1]:.0f} pips"
                                      "<extra>" + sym + "</extra>")
    _slot_axis(fig, labels)
    return _layout(fig, title or f"{value} by slot ({split}, all weekdays)", xaxis_title="slot (local time)",
                   yaxis_title=value, hovermode="x unified")


def weekday_heatmap(df: pl.DataFrame, symbol: str, value: str, *, split: str | None = "train",
                    family: str | None = None, diverging: bool = False, title: str | None = None) -> go.Figure:
    """ Weekday (rows) x slot (cols). Works on the slots table (descriptive values) or the tests table
        (pass `family`; cells whose verdict passes get a marker: ● confirmed, ○ holds direction). """
    g = df.filter((pl.col("symbol") == symbol) & (pl.col("weekday") != "all"))
    if split and "split" in g.columns:
        g = g.filter(pl.col("split") == split)
    if family:
        g = g.filter(pl.col("family") == family)
    labels = sorted(g["slot_label"].unique().to_list())
    days = [d for d in _WD_ORDER if d in set(g["weekday"].to_list())]
    z = np.full((len(days), len(labels)), np.nan)
    text = [["" for _ in labels] for _ in days]
    for r in g.iter_rows(named=True):
        i, j = days.index(r["weekday"]), labels.index(r["slot_label"])
        z[i, j] = r[value] if r[value] is not None else np.nan
        if "verdict" in r:
            text[i][j] = {"confirmed": "●", "holds direction": "○"}.get(r["verdict"], "")
    if diverging:
        lim = float(np.nanquantile(np.abs(z), 0.98)) if np.isfinite(z).any() else 1.0
        scale = {"colorscale": DIVERGING, "zmid": 0, "zmin": -lim, "zmax": lim}
    else:
        scale = {"colorscale": SEQUENTIAL}
    fig = go.Figure(go.Heatmap(z=z, x=labels, y=days, text=text, texttemplate="%{text}", xgap=1, ygap=2,
                               hovertemplate="%{y} %{x}: %{z:.3g}<extra></extra>", colorbar={"title": value}, **scale))
    fig.update_yaxes(autorange="reversed")
    _slot_axis(fig, labels)
    return _layout(fig, title or f"{symbol}: {value} by weekday and slot" + (f" ({family})" if family else ""),
                   xaxis_title="slot (local time)", height=360)


def slot_evidence(tests: pl.DataFrame, symbol: str, family: str, weekday: str = "all", fdr: float = 0.05) -> go.Figure:
    """ Two panels across the day: the training effect with the holdout effect on top, and -log10 p by verdict. """
    g = tests.filter((pl.col("symbol") == symbol) & (pl.col("family") == family) & (pl.col("weekday") == weekday)).sort("slot")
    labels = g["slot_label"].to_list()
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08, row_heights=[0.55, 0.45],
                        subplot_titles=("effect: training years (bars) vs holdout (dots)", "evidence on training years"))
    fig.add_bar(x=labels, y=g["effect_train"], name="train", marker_color=SERIES[0], row=1, col=1,
                hovertemplate="%{x}: %{y:.3g}<extra>train</extra>")
    fig.add_scatter(x=labels, y=g["effect_test"], name="holdout", mode="markers", row=1, col=1,
                    marker={"color": SERIES[1], "size": 8, "line": {"width": 1, "color": "white"}},
                    hovertemplate="%{x}: %{y:.3g}<extra>holdout</extra>")
    for verdict, color in VERDICT_COLORS.items():
        v = g.filter(pl.col("verdict") == verdict)
        if v.height:
            fig.add_scatter(x=v["slot_label"], y=-np.log10(v["p_train"].fill_nan(1.0).fill_null(1.0).to_numpy()),
                            mode="markers", name=verdict, marker={"color": color, "size": 9, "line": {"width": 1, "color": "white"}},
                            customdata=v.select("q_train", "years_same_sign").to_numpy(),
                            hovertemplate="%{x}: q %{customdata[0]:.3g}, years same sign %{customdata[1]:.0%}"
                                          "<extra>" + verdict + "</extra>", row=2, col=1)
    passed = tests.filter(pl.col("q_train") <= fdr)
    if passed.height:
        fig.add_hline(y=-np.log10(passed["p_train"].max()), line={"color": GRAY, "dash": "dash", "width": 1},
                      annotation_text=f"BH q ≤ {fdr} (whole scan)", annotation_position="top left", row=2, col=1)
    fig.add_hline(y=0, line={"color": GRAY, "width": 1}, row=1, col=1)
    fig.update_yaxes(title_text={"drift": "mean pips", "continuation": "agreement - chance",
                                 "box_break": "pips after break"}[family], row=1, col=1)
    fig.update_yaxes(title_text="-log10 p", row=2, col=1)
    _slot_axis(fig, labels)
    return _layout(fig, f"{symbol}: {family} across the day ({weekday})", height=560)
