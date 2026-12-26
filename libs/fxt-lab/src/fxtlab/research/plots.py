#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.plots`

Plotly figures for project notebooks: building blocks (ported from v1's
plotting) and one figure per pipeline stage. Each takes the stage's own table
(a `Preview.frame`, a stored artifact, a Dataset, an Evaluation or a LoadedRun)
and returns a `go.Figure`.

Building blocks
    price_figure(bars)                            price at bar close (line or candles), gaps collapsed
    add_price, add_event_markers, add_barrier_boxes, add_exit_markers, add_barrier_bands
    gap_breaks(t)                                 rangebreaks from the data's own gaps (FX week aware)

Stages
    price_events(bars, events)                    price with up/down events
    cusum_figure(bars, trace, events, h)          price + events, the running sums, z per bar
    labels_figure(labels, bars, bands=...)        one box per event (AFML style), exits, barrier bands
    event_figure(labels, bars, event_id)          one event up close, on the bars that were scanned
    label_outcomes(labels)                        outcome counts and mean return by outcome
    uniqueness_hist(weights)                      distribution of uniqueness
    folds_timeline(evaluation)                    train / test per fold
    cumulative_pnl(evals), fold_bars(evals, m)    one or more evaluations or recorded runs
    moves_figure(moves, bars, start, end)         buy / sell moves (aggregators.moves) shaded over price
    lake_moves_figure(lake, symbol, moves, ...)   the same, loading the lake's bars for the range
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal

import plotly.graph_objects as go
import polars as pl
from plotly.subplots import make_subplots

if TYPE_CHECKING:
    from fxtlake.paths import Lake
    from fxtlab.research.components.cv import CVConfig, Fold
    from fxtlab.research.harness import Dataset, Evaluation

__all__ = [
    "COLORS", "add_barrier_bands", "add_barrier_boxes", "add_event_markers", "add_exit_markers", "add_price",
    "barrier_box", "cumulative_pnl", "cusum_figure", "cv_folds", "event_figure", "fold_bars", "folds_timeline", "gap_breaks",
    "label_outcomes", "labels_figure", "price_events", "price_figure", "uniqueness_hist",
    "add_move_spans", "lake_moves_figure", "moves_figure",
]

HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)
COLORS = {
    "price": "#5b6472", "up": "#2e7d32", "down": "#c62828", "vertical": "#8a8a8a",
    "pt": "#2e7d32", "sl": "#c62828", "timeout": "#8a8a8a", "insufficient_data": "#d9d9d9",
    "box_fill": "rgba(120, 120, 120, 0.07)", "band_up": "rgba(46, 125, 50, 0.55)",
    "band_down": "rgba(198, 40, 40, 0.55)", "train": "#a8dadc", "purged": "#f4a261", "test": "#1d3557",
    "move_ended": "rgba(46, 125, 50, 0.13)", "move_timeout": "rgba(138, 138, 138, 0.18)",
    "move_open": "rgba(244, 162, 97, 0.20)", "move_window": "rgba(46, 125, 50, 0.22)", "level": "#2e7d32",
    "move_ended_sell": "rgba(198, 40, 40, 0.13)", "move_window_sell": "rgba(198, 40, 40, 0.22)",
    "level_sell": "#c62828", "trough": "#1d3557",
}
_SEQ = ("#1d3557", "#e76f51", "#2a9d8f", "#f4a261", "#6d597a", "#8d99ae")


def _layout(fig: go.Figure, title: str, height: int = 380) -> go.Figure:
    fig.update_layout(title=title, height=height, margin={"t": 50, "b": 30, "l": 60, "r": 20},
                      legend={"orientation": "h", "y": 1.02, "x": 1, "xanchor": "right", "yanchor": "bottom"},
                      template="plotly_white")
    return fig


def _window(df: pl.DataFrame, col: str, start: datetime | None, end: datetime | None) -> pl.DataFrame:
    if start is not None:
        df = df.filter(pl.col(col) >= start)
    if end is not None:
        df = df.filter(pl.col(col) <= end)
    return df


#!================================================================================(80)
#! building blocks
#!--------------------------------------------------------------------------------(80)
def gap_breaks(t: pl.Series, gap_over: timedelta = timedelta(hours=3)) -> list[dict]:
    """ Plotly rangebreaks for every gap in `t` longer than `gap_over`: one per gap (weekends,
        holidays, outages), from the data itself, so FX's Fri 22:00 -> Sun 22:00 close needs no
        calendar rules and it stays fast over years of data. """
    t = t.drop_nulls().sort()
    df = pl.DataFrame({"a": t, "b": t.shift(-1)}).filter((pl.col("b") - pl.col("a")) > gap_over)
    inset = timedelta(minutes=1)                      # keep the bars either side of a gap visible
    return [{"bounds": [(a + inset).isoformat(), (b - inset).isoformat()]} for a, b in df.iter_rows()]


def _with_close(bars: pl.DataFrame, width: timedelta) -> pl.DataFrame:
    return bars.with_columns((pl.col("time") + width).alias("t")).sort("t")


def add_price(fig: go.Figure, bars_with_t: pl.DataFrame, *, price: str = "mid_close",
              kind: Literal["line", "candles"] = "line", name: str = "price", color: str = COLORS["price"],
              width: float = 1.2, row: int | None = None, col: int | None = None) -> go.Figure:
    """ A price trace at bar close (`t`). Candles need mid_open/high/low/close. """
    df = bars_with_t
    where = {"row": row, "col": col} if row else {}
    if kind == "candles":
        fig.add_trace(go.Candlestick(x=df["t"].to_list(), open=df["mid_open"].to_list(),
                                     high=df["mid_high"].to_list(), low=df["mid_low"].to_list(),
                                     close=df["mid_close"].to_list(), name=name, increasing_line_color="#7a8a99",
                                     decreasing_line_color="#3d4650"), **where)
        fig.update_xaxes(rangeslider_visible=False)
    else:
        fig.add_trace(go.Scatter(x=df["t"].to_list(), y=df[price].to_list(), mode="lines", name=name,
                                 line={"color": color, "width": width},
                                 hovertemplate="%{x|%Y-%m-%d %H:%M}<br>%{y:.5f}<extra></extra>"), **where)
    return fig


def price_figure(bars: pl.DataFrame, *, price: str = "mid_close", kind: Literal["line", "candles"] = "line",
                 width: timedelta = HOUR, hide_gaps: bool = True, gap_over: timedelta = timedelta(hours=3),
                 title: str | None = None, name: str = "price") -> go.Figure:
    """ Base figure: price at bar close (bars are stamped with their open time), gaps collapsed. """
    df = _with_close(bars, width)
    fig = add_price(go.Figure(), df, price=price, kind=kind, name=name)
    fig.update_layout(template="plotly_white", title=title, hovermode="closest", yaxis_title=price,
                      legend={"orientation": "v", "yanchor": "top", "y": 1, "x": 1.01, "groupclick": "togglegroup"},
                      margin={"l": 60, "r": 20, "t": 50 if title else 20, "b": 40})
    if hide_gaps:
        fig.update_xaxes(rangebreaks=gap_breaks(df["t"], gap_over=gap_over))
    return fig


def _hover(cols: list[str], start: int = 0) -> str:
    return "".join(f"<br>{c}: %{{customdata[{i + start}]}}" for i, c in enumerate(cols))


def _fmt(df: pl.DataFrame, cols: list[str]) -> list[list]:
    exprs = [pl.col(c).round(6).cast(pl.String) if df.schema[c].is_float() else pl.col(c).cast(pl.String)
             for c in cols]
    return df.select(exprs).fill_null("—").rows()


def add_event_markers(fig: go.Figure, events: pl.DataFrame, *, hover_cols: list[str] | None = None,
                      size: int = 10, name_prefix: str = "event", row: int | None = None,
                      col: int | None = None) -> go.Figure:
    """ Triangle at (t0, price_t0): up = direction +1, down = -1. """
    hover_cols = hover_cols if hover_cols is not None else [
        c for c in events.columns if c not in ("t0", "price_t0", "symbol")]
    where = {"row": row, "col": col} if row else {}
    for d, sym, color, label in ((1, "triangle-up", COLORS["up"], "↑"), (-1, "triangle-down", COLORS["down"], "↓")):
        sub = events.filter(pl.col("direction") == d)
        if sub.is_empty():
            continue
        fig.add_trace(go.Scatter(
            x=sub["t0"].to_list(), y=sub["price_t0"].to_list(), mode="markers", name=f"{name_prefix} {label}",
            marker={"symbol": sym, "size": size, "color": color, "line": {"width": 0.5, "color": "white"}},
            customdata=_fmt(sub, hover_cols),
            hovertemplate="t0: %{x|%Y-%m-%d %H:%M}<br>price_t0: %{y:.5f}" + _hover(hover_cols) + "<extra></extra>",
        ), **where)
    return fig


def add_barrier_boxes(fig: go.Figure, labels: pl.DataFrame, *, clip_at_exit: bool = False, fill: bool = True,
                      exits: bool = True, legendgroup: str = "barriers") -> go.Figure:
    """ López de Prado-style boxes: [t0, vertical_time] x [lower, upper] per event, as a handful of
        None-separated traces (thousands of events stay responsive; each part toggles from the
        legend). `clip_at_exit` ends each box at t1. Needs the triple barrier's extras. """
    df = labels.filter(pl.col("upper").is_not_null() & pl.col("vertical_time").is_not_null())
    if df.is_empty():
        return fig
    t0 = df["t0"].to_list()
    x1 = df["t1" if clip_at_exit else "vertical_time"].to_list()
    up, lo = df["upper"].to_list(), df["lower"].to_list()

    def segs(pairs):
        x, y = [], []
        for (xa, ya), (xb, yb) in pairs:
            x += [xa, xb, None]
            y += [ya, yb, None]
        return x, y

    if fill:
        x, y = [], []
        for a, b, u, lw in zip(t0, x1, up, lo, strict=True):
            x += [a, b, b, a, a, None]
            y += [lw, lw, u, u, lw, None]
        fig.add_trace(go.Scatter(x=x, y=y, mode="lines", fill="toself", fillcolor=COLORS["box_fill"],
                                 line={"width": 0}, hoverinfo="skip", name="box", legendgroup=legendgroup,
                                 showlegend=False))
    for label, pairs, color, dash in (
        ("upper barrier", [((a, u), (b, u)) for a, b, u in zip(t0, x1, up, strict=True)], COLORS["up"], "solid"),
        ("lower barrier", [((a, lw), (b, lw)) for a, b, lw in zip(t0, x1, lo, strict=True)], COLORS["down"], "solid"),
        ("vertical barrier", [((b, lw), (b, u)) for b, u, lw in zip(x1, up, lo, strict=True)], COLORS["vertical"],
         "dash"),
        ("entry", [((a, lw), (a, u)) for a, u, lw in zip(t0, up, lo, strict=True)], COLORS["vertical"], "dot"),
    ):
        x, y = segs(pairs)
        fig.add_trace(go.Scatter(x=x, y=y, mode="lines", name=label, legendgroup=legendgroup,
                                 line={"color": color, "width": 1.3, "dash": dash}, hoverinfo="skip",
                                 showlegend=label != "entry"))
    if exits:
        add_exit_markers(fig, df)
    return fig


_EXIT_STYLE = {"upper": ("circle", COLORS["up"]), "lower": ("circle", COLORS["down"]),
               "vertical": ("x", COLORS["vertical"]), "pt": ("circle", COLORS["up"]),
               "sl": ("circle", COLORS["down"]), "timeout": ("x", COLORS["vertical"])}


def add_exit_markers(fig: go.Figure, labels: pl.DataFrame) -> go.Figure:
    """ A marker at each (t1, exit_price), by outcome (or touch when there's no outcome). """
    by = "outcome" if "outcome" in labels.columns else "touch"
    hover_cols = [c for c in ("event_id", "touch", "side", "outcome", "ret", "hours_to_exit") if c in labels.columns]
    df = labels.filter(pl.col("t1").is_not_null())
    for key in df[by].unique(maintain_order=True).to_list():
        sub = df.filter(pl.col(by) == key)
        sym, color = _EXIT_STYLE.get(key, ("diamond", "#555"))
        fig.add_trace(go.Scatter(
            x=sub["t1"].to_list(), y=sub["exit_price"].to_list(), mode="markers", name=f"exit: {key}",
            marker={"symbol": sym, "size": 8, "color": color, "line": {"width": 1, "color": "white"}},
            customdata=_fmt(sub, hover_cols),
            hovertemplate="t1: %{x|%Y-%m-%d %H:%M}<br>exit_price: %{y:.5f}" + _hover(hover_cols) + "<extra></extra>",
        ))
    return fig


def add_barrier_bands(fig: go.Figure, bands: pl.DataFrame, *, shade: bool = True) -> go.Figure:
    """ Where the barriers would sit for an entry at each bar close (`TripleBarrierLabeler.bands`:
        t, upper, lower). """
    b = bands.drop_nulls(["upper", "lower"])
    x = b["t"].to_list()
    fig.add_trace(go.Scatter(x=x, y=b["upper"].to_list(), mode="lines", name="upper band", legendgroup="bands",
                             line={"color": COLORS["band_up"], "width": 1, "dash": "dot"},
                             hovertemplate="%{x|%Y-%m-%d %H:%M}<br>upper: %{y:.5f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=x, y=b["lower"].to_list(), mode="lines", name="lower band", legendgroup="bands",
                             line={"color": COLORS["band_down"], "width": 1, "dash": "dot"},
                             fill="tonexty" if shade else None, fillcolor="rgba(120,120,160,0.05)",
                             hovertemplate="%{x|%Y-%m-%d %H:%M}<br>lower: %{y:.5f}<extra></extra>"))
    return fig


#!================================================================================(80)
#! stages
#!--------------------------------------------------------------------------------(80)
def price_events(bars: pl.DataFrame, events: pl.DataFrame, *, price: str = "mid_close", width: timedelta = HOUR,
                 title: str = "events", start: datetime | None = None, end: datetime | None = None,
                 kind: Literal["line", "candles"] = "line") -> go.Figure:
    """ Price at bar close with a marker per event (hover: the sampler's extras). """
    b = _window(bars, "time", start - width if start else None, end)
    ev = _window(events, "t0", start, end)
    fig = price_figure(b, price=price, width=width, kind=kind, title=f"{title} · {ev.height:,} events")
    return add_event_markers(fig, ev, hover_cols=[c for c in ev.columns if c not in ("t0", "price_t0", "symbol")])


def cusum_figure(bars: pl.DataFrame, trace: pl.DataFrame, events: pl.DataFrame, h: float, *,
                 price: str = "mid_close", width: timedelta = HOUR, start: datetime | None = None,
                 end: datetime | None = None, title: str = "CUSUM") -> go.Figure:
    """ Three panels: price + events, the running sums S⁺ / S⁻ against ±h, and z per bar.
        `trace` from `cusum_trace` (t, ret, vol, z, s_up, s_dn, direction). """
    b = _window(_with_close(bars, width), "t", start, end)
    tr = _window(trace, "t", start, end)
    ev = _window(events, "t0", start, end)
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.55, 0.3, 0.15])
    add_price(fig, b, price=price, row=1, col=1)
    add_event_markers(fig, ev, hover_cols=[c for c in ("event_id", "direction", "ret", "z", "vol") if c in ev.columns],
                      row=1, col=1)
    x = tr["t"].to_list()
    fig.add_trace(go.Scatter(x=x, y=tr["s_up"].to_list(), name="S⁺", mode="lines",
                             line={"color": COLORS["up"], "width": 1.3, "shape": "hv"}), row=2, col=1)
    fig.add_trace(go.Scatter(x=x, y=tr["s_dn"].to_list(), name="S⁻", mode="lines",
                             line={"color": COLORS["down"], "width": 1.3, "shape": "hv"}), row=2, col=1)
    for lvl in (h, -h):
        fig.add_hline(y=lvl, line_dash="dash", line_color="#888", row=2, col=1, annotation_text=f"{lvl:+g}",
                      annotation_position="right")
    f = tr.filter(pl.col("direction") != 0)
    fig.add_trace(go.Scatter(
        x=f["t"].to_list(),
        y=f.select(pl.when(pl.col("direction") == 1).then(pl.col("s_up")).otherwise(pl.col("s_dn"))).to_series().to_list(),
        mode="markers", name="fire", marker={"color": "#333", "size": 6, "symbol": "circle-open"}), row=2, col=1)
    fig.add_trace(go.Bar(x=x, y=tr["z"].to_list(), name="z", opacity=0.6,
                         marker_color=[COLORS["up"] if (v or 0) >= 0 else COLORS["down"] for v in tr["z"].to_list()]),
                  row=3, col=1)
    fig.update_layout(template="plotly_white", height=760, hovermode="x unified", bargap=0,
                      title=f"{title} · {ev.height} events in window", legend={"orientation": "h", "y": 1.04, "x": 0},
                      margin={"l": 60, "r": 40, "t": 80, "b": 30})
    fig.update_yaxes(title_text=price, row=1, col=1)
    fig.update_yaxes(title_text="cum. z", row=2, col=1)
    fig.update_yaxes(title_text="z", row=3, col=1)
    fig.update_xaxes(rangebreaks=gap_breaks(b["t"]))
    return fig


def labels_figure(labels: pl.DataFrame, bars: pl.DataFrame, *, bands: pl.DataFrame | None = None,
                  start: datetime | None = None, end: datetime | None = None, clip_at_exit: bool = False,
                  price: str = "mid_close", width: timedelta = HOUR, kind: Literal["line", "candles"] = "line",
                  title: str | None = None) -> go.Figure:
    """ Price + one box per event + exits (+ the barrier bands), triple barrier labels. """
    f = _window(labels, "t0", start, end)
    right = f["vertical_time"].max() if f.height else end
    if end is not None and right is not None:
        right = max(end, right)
    b = _window(bars, "time", start - width if start else None, right)
    strategy = f["strategy_id"][0] if f.height and "strategy_id" in f.columns else "labels"
    fig = price_figure(b, price=price, width=width, kind=kind, title=title or f"{strategy} · {f.height} events")
    if bands is not None:
        add_barrier_bands(fig, _window(bands, "t", start, right))
    add_barrier_boxes(fig, f, clip_at_exit=clip_at_exit)
    return add_event_markers(fig, f, hover_cols=[c for c in ("event_id", "direction", "side", "vol") if c in f.columns])


def event_figure(labels: pl.DataFrame, bars: pl.DataFrame, event_id: str, *, scan_bars: pl.DataFrame | None = None,
                 scan_width: timedelta = timedelta(minutes=1), width: timedelta = HOUR,
                 bands: pl.DataFrame | None = None, pad: timedelta = timedelta(hours=6), price: str = "mid_close",
                 kind: Literal["line", "candles"] = "line") -> go.Figure:
    """ One event up close: the path inside its box, on `scan_bars` (e.g. 1MIN) when given. """
    row = labels.filter(pl.col("event_id") == event_id)
    if row.is_empty():
        raise KeyError(event_id)
    r = row.row(0, named=True)
    if r.get("vertical_time") is None:
        raise ValueError(f"event {event_id} has no barriers ({r.get('touch', r['status'])})")
    lo, hi = r["t0"] - pad, r["vertical_time"] + pad
    src, w = (scan_bars, scan_width) if scan_bars is not None else (bars, width)
    src = src.filter((pl.col("time") >= lo - w) & (pl.col("time") <= hi))
    outcome = f" · outcome={r['outcome']}" if "outcome" in r else ""
    fig = price_figure(src, price=price, kind=kind, width=w,
                       title=f"{event_id} · side {r['side']:+d} · touch={r.get('touch')}{outcome}")
    if bands is not None:
        add_barrier_bands(fig, bands.filter(pl.col("t").is_between(lo, hi)))
    add_barrier_boxes(fig, row)
    return add_event_markers(fig, row, hover_cols=["event_id", "direction", "vol"], size=13)


def barrier_box(labels: pl.DataFrame, bars: pl.DataFrame, event_id: str, **kw) -> go.Figure:
    """ Alias of `event_figure` (kept for the p04 notebook). """
    return event_figure(labels, bars, event_id, **kw)


def label_outcomes(labels: pl.DataFrame, *, by: str = "outcome") -> go.Figure:
    """ Count and mean side-adjusted return (bp) per outcome. """
    g = (labels.group_by(by).agg(pl.len().alias("n"), (pl.col("ret").mean() * 1e4).alias("mean_bp"))
         .sort(by))
    fig = go.Figure()
    fig.add_trace(go.Bar(x=g[by], y=g["n"], name="labels",
                         marker_color=[COLORS.get(v, "#888") for v in g[by]]))
    fig.add_trace(go.Scatter(x=g[by], y=g["mean_bp"], name="mean ret (bp)", yaxis="y2", mode="markers",
                             marker={"size": 12, "color": "#000", "symbol": "diamond"}))
    fig.update_layout(yaxis2={"overlaying": "y", "side": "right", "title": "bp"}, yaxis={"title": "labels"})
    return _layout(fig, f"labels by {by}", 320)


def uniqueness_hist(weights: pl.DataFrame, *, bins: int = 30) -> go.Figure:
    u = weights["uniqueness"].drop_nulls()
    fig = go.Figure(go.Histogram(x=u, nbinsx=bins, marker_color=COLORS["test"]))
    fig.update_layout(xaxis_title="uniqueness", yaxis_title="labels")
    return _layout(fig, f"uniqueness · mean {u.mean():.3f} · ≈{u.sum():,.0f} independent of {u.len():,}", 300)


def folds_timeline(evaluation: Evaluation) -> go.Figure:
    """ For each fold: training span, purged rows, test span (by t0). """
    f = evaluation.dataset.frame
    fig = go.Figure()
    for fold in evaluation.folds:
        for part, rows in (("train", fold.train), ("test", fold.test)):
            t = f[rows]["t0"]
            if t.len():
                fig.add_trace(go.Scatter(x=[t.min(), t.max()], y=[fold.label, fold.label], mode="lines",
                                         line={"width": 14, "color": COLORS[part]}, name=part,
                                         legendgroup=part, showlegend=fold.index == 0,
                                         hovertext=f"{part}: {len(rows):,} rows"))
    fig.update_yaxes(autorange="reversed", title="test block")
    fig.update_xaxes(type="date")
    return _layout(fig, "walk-forward folds", 60 + 34 * len(evaluation.folds))


def cv_folds(dataset: Dataset, schemes: Mapping[str, CVConfig | Iterable[Fold]]) -> go.Figure:
    """ Several CV schemes on one dataset, fold by fold: training and test spans (by t0).
        `schemes` maps a name to a CV config or to folds already made, e.g.
        `{"expanding": WalkForward(), "rolling 2y": WalkForward(window={"type": "rolling", "years": 2})}`. """
    f = dataset.frame
    fig = go.Figure()
    rows: list[str] = []
    first = True
    by_name = {n: list(s.folds(dataset) if hasattr(s, "folds") else s) for n, s in schemes.items()}
    labels = sorted({fold.label for folds in by_name.values() for fold in folds})
    for label in labels:
        for name, folds in by_name.items():
            fold = next((x for x in folds if x.label == label), None)
            if fold is None:
                continue
            y = f"{label} · {name}"
            rows.append(y)
            for part, idx in (("train", fold.train), ("test", fold.test)):
                t = f[idx]["t0"]
                if t.len():
                    fig.add_trace(go.Scatter(x=[t.min(), t.max()], y=[y, y], mode="lines",
                                             line={"width": 12, "color": COLORS[part]}, name=part,
                                             legendgroup=part, showlegend=first,
                                             hovertext=f"{name} {label} {part}: {len(idx):,} rows"))
            first = False
    fig.update_yaxes(autorange="reversed", categoryorder="array", categoryarray=rows, title="test block · scheme")
    fig.update_xaxes(type="date")
    return _layout(fig, "walk-forward folds by scheme", 60 + 26 * len(rows))


def _as_dict(evals) -> dict[str, Evaluation]:
    if isinstance(evals, Mapping):
        return dict(evals)
    evals = list(evals) if isinstance(evals, Iterable) else [evals]
    return {e.name: e for e in evals}


def cumulative_pnl(evals, *, unit: str = "bp") -> go.Figure:
    """ Cumulative net P&L of each evaluation's trades, by exit time. """
    fig = go.Figure()
    for i, (name, ev) in enumerate(_as_dict(evals).items()):
        t = ev.predictions.filter(pl.col("size") > 0).sort("t1")
        fig.add_trace(go.Scatter(x=t["t1"], y=t["net"].cum_sum() * 1e4, mode="lines", name=name,
                                 line={"color": _SEQ[i % len(_SEQ)]}))
    fig.update_layout(yaxis_title=f"cumulative net ({unit}, unit size)")
    return _layout(fig, "cumulative net P&L")


def fold_bars(evals, metric: str = "net_bp") -> go.Figure:
    """ One metric per fold for each evaluation, side by side. """
    fig = go.Figure()
    for i, (name, ev) in enumerate(_as_dict(evals).items()):
        m = ev.metrics.filter((pl.col("name") == metric) & pl.col("fold").is_not_null()).sort("fold")
        fig.add_trace(go.Bar(x=m["label"], y=m["value"], name=name, marker_color=_SEQ[i % len(_SEQ)]))
    fig.update_layout(barmode="group", yaxis_title=metric)
    return _layout(fig, f"{metric} by fold", 320)


#!================================================================================(80)
#! moves (fxtlab.research.aggregators.moves)
#!--------------------------------------------------------------------------------(80)
def _moves_in(moves: pl.DataFrame, start: datetime | None, end: datetime | None) -> pl.DataFrame:
    """ Moves overlapping [start, end]; a move with no end_time runs on indefinitely. """
    if start is not None:
        moves = moves.filter(pl.col("end_time").is_null() | (pl.col("end_time") >= start))
    if end is not None:
        moves = moves.filter(pl.col("start_time") <= end)
    return moves.sort("start_time")


def _move_color(key: str, side: str) -> str:
    """ COLORS[key] for buy moves, COLORS[key + "_sell"] (if there is one) for sell moves. """
    return COLORS.get(f"{key}_sell", COLORS[key]) if side == "sell" else COLORS[key]


def add_move_spans(fig: go.Figure, moves: pl.DataFrame, *, open_until: datetime | None = None,
                   show_windows: bool = False, show_level: bool = True, show_trough: bool = False) -> go.Figure:
    """ Shade each move from start_time to end_time (colour by status and side; moves
        without an end run to `open_until`), its level from start_time to the crossing, a
        hoverable peak marker and an end marker. Moves without a `side` column are buy moves:
        buy moves are green with the peak above, sell moves red with the peak below.
        `show_windows` also shades the triggering window a little darker; `show_trough`
        marks where each move began (needs trough_time / trough_price). """
    if "side" not in moves.columns:
        moves = moves.with_columns(pl.lit("buy").alias("side"))
    shapes = []
    for r in moves.iter_rows(named=True):
        x1 = r["end_time"] or open_until
        if x1 is None:
            continue
        common = {"type": "rect", "xref": "x", "yref": "paper", "y0": 0, "y1": 1, "layer": "below",
                  "line": {"width": 0}}
        status = f"move_{r['status']}" if f"move_{r['status']}" in COLORS else "move_ended"
        shapes.append({**common, "x0": r["start_time"], "x1": x1, "fillcolor": _move_color(status, r["side"])})
        if show_windows:
            shapes.append({**common, "x0": r["window_start"], "x1": r["window_end"],
                           "fillcolor": _move_color("move_window", r["side"])})
    fig.update_layout(shapes=[*fig.layout.shapes, *shapes])

    if show_level and moves.height:
        for side in ("buy", "sell"):
            part = moves.filter(pl.col("side") == side)
            if part.is_empty():
                continue
            xs, ys = [], []
            for r in part.iter_rows(named=True):
                xs += [r["start_time"], r["cross_time"], None]
                ys += [r["level"], r["level"], None]
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", name="level",
                                     legendgroup="level", showlegend=side == moves["side"][0],
                                     line={"color": _move_color("level", side), "width": 1.6, "dash": "dash"},
                                     hoverinfo="skip"))

    if moves.height:
        hover = moves.with_columns(
            (pl.col("end_time") - pl.col("start_time")).dt.total_minutes().alias("minutes"),
        )
        cols = [c for c in ["side", "start_time", "end_time", "minutes", "peak_pips", "move_pips", "tick_count",
                            "status"] if c in hover.columns]
        sell = (hover["side"] == "sell").to_list()
        fig.add_trace(go.Scatter(
            x=hover["peak_time"].to_list(), y=hover["peak_price"].to_list(), mode="markers", name="peak",
            marker={"symbol": ["triangle-up" if s else "triangle-down" for s in sell], "size": 9,
                    "color": [COLORS["down"] if s else COLORS["up"] for s in sell]},
            customdata=_fmt(hover, cols),
            hovertemplate="peak: %{x|%Y-%m-%d %H:%M}<br>%{y:.5f}" + _hover(cols) + "<extra></extra>",
        ))
        ended = moves.filter(pl.col("end_time").is_not_null())
        if ended.height:
            fig.add_trace(go.Scatter(
                x=ended["end_time"].to_list(), y=ended["end_price"].to_list(), mode="markers", name="end",
                marker={"symbol": "x", "size": 7, "color": COLORS["down"]},
                hovertemplate="end: %{x|%Y-%m-%d %H:%M:%S}<br>%{y:.5f}<extra></extra>",
            ))
        if show_trough and "trough_time" in moves.columns:
            fig.add_trace(go.Scatter(
                x=moves["trough_time"].to_list(), y=moves["trough_price"].to_list(), mode="markers", name="trough",
                marker={"symbol": "circle-open", "size": 8, "color": COLORS["trough"], "line": {"width": 2}},
                hovertemplate="trough: %{x|%Y-%m-%d %H:%M:%S}<br>%{y:.5f}<extra></extra>",
            ))
    return fig


def moves_figure(moves: pl.DataFrame, bars: pl.DataFrame, *, start: datetime | None = None,
                 end: datetime | None = None, price: str = "mid_close", width: timedelta = MINUTE,
                 kind: Literal["line", "candles"] = "line", show_windows: bool = False,
                 show_trough: bool = False, title: str | None = None) -> go.Figure:
    """ Price (`bars`, e.g. 1MIN, stamped with open time) over [start, end] with every move
        that overlaps it shaded. """
    bars = _window(bars.with_columns((pl.col("time") + width).alias("_t")), "_t", start, end).drop("_t")
    if bars.is_empty():
        raise ValueError(f"no bars between {start} and {end}")
    moves = _moves_in(moves, start, end)
    fig = price_figure(bars, price=price, kind=kind, width=width, title=title)
    last = bars["time"].max() + width
    add_move_spans(fig, moves, open_until=last, show_windows=show_windows, show_trough=show_trough)
    first = bars["time"].min()
    fig.update_xaxes(range=[start or first, end or last])      # keep spans that start earlier in frame
    return fig


def lake_moves_figure(lake: Lake, symbol: str, moves: pl.DataFrame, *, start: datetime, end: datetime,
                      interval: str = "1MIN", source: str = "dukascopy", market: str = "forex",
                      **kw) -> go.Figure:
    """ `moves_figure` with the symbol's `interval` bars read from lake/derived for [start, end].
        `start` / `end` must be timezone-aware (UTC). """
    from fxtlake.derived.bars import INTERVALS

    width = timedelta(seconds=INTERVALS[interval].seconds)
    bars = (
        lake.scan_lf("derived", keys=False, source=source, market=market, symbol=symbol, interval=interval)
        .filter((pl.col("time") >= start - width) & (pl.col("time") <= end))
        .collect()
    )
    sides = set(moves["side"]) if "side" in moves.columns and moves.height else {"buy"}
    kw.setdefault("title", f"{symbol} {sides.pop() + ' ' if len(sides) == 1 else ''}moves")
    return moves_figure(moves, bars, start=start, end=end, width=width, **kw)
