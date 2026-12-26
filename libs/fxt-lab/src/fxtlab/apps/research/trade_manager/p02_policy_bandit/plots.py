#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p02_policy_bandit: plotly figures

    cumulative(res, kind)      cumulative net R per variant over the test years
    by_year(res)               net R per proposal per test year, per variant (real and random)
    choices(res, kind)         which policy each variant picked, per test year
    importance(res)            share of model gain per feature
    gap(res)                   best_fixed's R on accepted vs declined proposals, for the decline variants
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import plotly.graph_objects as go
import polars as pl
from plotly.subplots import make_subplots

from .study import DECLINE, BanditResults

__all__ = ["cumulative", "by_year", "choices", "importance", "gap"]


def cumulative(res: BanditResults, kind: str = "real") -> go.Figure:
    d = (res.decisions.filter(pl.col("kind") == kind)
         .group_by("variant", pl.col("time").dt.date().alias("date")).agg(pl.col("net_r").sum())
         .sort("variant", "date").with_columns(pl.col("net_r").cum_sum().over("variant").alias("cum_r")))
    fig = go.Figure()
    for v in sorted(d["variant"].unique().to_list()):
        q = d.filter(pl.col("variant") == v)
        fig.add_scatter(x=q["date"], y=q["cum_r"], mode="lines", name=v)
    fig.update_layout(title=f"cumulative net R over the test years ({kind} proposals)", yaxis_title="R", height=420)
    return fig


def by_year(res: BanditResults) -> go.Figure:
    kinds = list(res.cfg.kinds)
    fig = make_subplots(rows=1, cols=len(kinds), subplot_titles=kinds, shared_yaxes=True)
    for i, kind in enumerate(kinds, start=1):
        t = (res.decisions.filter(pl.col("kind") == kind).group_by("variant", "test_year")
             .agg(pl.col("net_r").mean()).sort("variant", "test_year"))
        for v in sorted(t["variant"].unique().to_list()):
            q = t.filter(pl.col("variant") == v)
            fig.add_bar(x=q["test_year"], y=q["net_r"], name=v, legendgroup=v, showlegend=i == 1, row=1, col=i)
    fig.update_layout(barmode="group", title="net R per proposal by test year", height=420)
    return fig


def choices(res: BanditResults, kind: str = "real", variant: str = "select") -> go.Figure:
    t = (res.decisions.filter((pl.col("kind") == kind) & (pl.col("variant") == variant))
         .group_by("test_year", "action").len()
         .with_columns((pl.col("len") / pl.col("len").sum().over("test_year")).alias("share")).sort("test_year"))
    fig = go.Figure()
    for a in sorted(t["action"].unique().to_list(), key=lambda a: (a == DECLINE, a)):
        q = t.filter(pl.col("action") == a)
        fig.add_bar(x=q["test_year"], y=q["share"], name=a)
    fig.update_layout(barmode="stack", title=f"what {variant} picked ({kind})", yaxis_tickformat=".0%", height=400)
    return fig


def importance(res: BanditResults) -> go.Figure:
    t = res.importance
    fig = go.Figure()
    for kind in t["kind"].unique().sort().to_list():
        q = t.filter(pl.col("kind") == kind).sort("gain")
        fig.add_bar(y=q["feature"], x=q["gain"], orientation="h", name=kind)
    fig.update_layout(barmode="group", title=f"feature importance ({res.cfg.model}, summed over folds and policies)",
                      xaxis_tickformat=".0%", height=520)
    return fig


def gap(res: BanditResults) -> go.Figure:
    base = res.decisions.filter(pl.col("variant") == "best_fixed").select("kind", "proposal_id", pl.col("net_r").alias("b"))
    d = (res.decisions.filter(pl.col("variant").is_in(["select_decline", "gate"]))
         .join(base, on=["kind", "proposal_id"])
         .with_columns(pl.when(pl.col("action") == DECLINE).then(pl.lit("declined")).otherwise(pl.lit("accepted"))
                       .alias("group"))
         .group_by("kind", "variant", "group").agg(pl.col("b").mean(), pl.len()).sort("kind", "variant", "group"))
    fig = go.Figure()
    for g, color in (("accepted", "#2a9d8f"), ("declined", "#999999")):
        q = d.filter(pl.col("group") == g)
        fig.add_bar(x=[f"{k} · {v}" for k, v in zip(q["kind"], q["variant"], strict=True)], y=q["b"], name=g,
                    marker_color=color, text=[f"n={n}" for n in q["len"]])
    fig.update_layout(barmode="group", title="best_fixed's net R on accepted vs declined proposals", yaxis_title="R",
                      height=400)
    return fig
