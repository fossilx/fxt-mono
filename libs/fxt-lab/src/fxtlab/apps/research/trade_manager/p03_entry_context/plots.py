#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p03_entry_context: plotly figures

    hypotheses(res)              group A vs group B net R per hypothesis, real and random
    buckets(res, feature)        net R by bucket of one context feature, real vs random
    filter_gap(res)              accepted vs declined net R per feature set, real and random
    importance(res)              model gain per feature (entry+context set)
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import plotly.graph_objects as go
import polars as pl
from plotly.subplots import make_subplots

from .study import ContextResults

__all__ = ["hypotheses", "buckets", "filter_gap", "importance"]

A, B, GREY = "#2a9d8f", "#e76f51", "#999999"


def hypotheses(res: ContextResults) -> go.Figure:
    kinds = list(res.cfg.kinds)
    fig = make_subplots(rows=1, cols=len(kinds), subplot_titles=kinds, shared_yaxes=True)
    for i, kind in enumerate(kinds, start=1):
        h = res.hypotheses.filter(pl.col("kind") == kind)
        x = [f"{k}" for k in h["key"]]
        fig.add_bar(x=x, y=h["r_a"], name="group A", marker_color=A, showlegend=i == 1, row=1, col=i,
                    text=[f"t {t:+.1f}" if t is not None else "" for t in h["t"]], textposition="outside")
        fig.add_bar(x=x, y=h["r_b"], name="group B", marker_color=B, showlegend=i == 1, row=1, col=i)
    fig.update_layout(barmode="group", title="net R per trade: group A vs B (t of the difference on A)", height=420)
    return fig


def buckets(res: ContextResults, feature: str) -> go.Figure:
    fig = go.Figure()
    for kind, color in (("real", A), ("random", GREY)):
        q = res.buckets.filter((pl.col("kind") == kind) & (pl.col("feature") == feature))
        labels = [f"{b} [{lo:.2g}, {hi:.2g}]" if b.startswith("q") else b for b, lo, hi in
                  zip(q["bucket"], q["lo"], q["hi"], strict=True)]
        fig.add_bar(x=labels, y=q["net_r"], name=kind, marker_color=color, text=[f"n={n}" for n in q["n"]])
    fig.update_layout(barmode="group", title=f"net R per trade by {feature}", yaxis_title="R", height=380)
    return fig


def filter_gap(res: ContextResults) -> go.Figure:
    s = res.filter_summary()
    x = [f"{k} · {f}" for k, f in zip(s["kind"], s["feature_set"], strict=True)]
    fig = go.Figure()
    fig.add_bar(x=x, y=s["r_accepted"], name="accepted", marker_color=A,
                text=[f"{a:.0%}" for a in s["accept_rate"]], textposition="outside")
    fig.add_bar(x=x, y=s["r_declined"], name="declined", marker_color=GREY)
    fig.update_layout(barmode="group", title="walk-forward filter: net R of accepted vs declined proposals "
                                             "(label = share accepted)", yaxis_title="R", height=400)
    return fig


def importance(res: ContextResults, feature_set: str = "entry+context") -> go.Figure:
    t = res.importance.filter(pl.col("feature_set") == feature_set)
    fig = go.Figure()
    for kind in t["kind"].unique().sort().to_list():
        q = t.filter(pl.col("kind") == kind).sort("gain")
        fig.add_bar(y=q["feature"], x=q["gain"], orientation="h", name=kind)
    fig.update_layout(barmode="group", title=f"feature importance ({res.cfg.model}, {feature_set})",
                      xaxis_tickformat=".0%", height=640)
    return fig
