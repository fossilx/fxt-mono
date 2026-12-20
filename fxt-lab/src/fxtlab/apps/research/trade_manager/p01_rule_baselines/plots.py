#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
trade_manager/p01_rule_baselines: plotly figures

    proposals_chart(md, props, start, days=5)     hourly candles + proposals + their stops
    equity(res)                                   cumulative R per policy (real proposals)
    r_distribution(res)                           R per trade per policy, real vs random
    vs_random(res)                                net R per trade: real vs each random seed
    year_heatmap(res)                             policy x year, net R per trade
    episode_chart(md, prop, policy, broker)       one trade replayed: price, stop, fills
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

import plotly.graph_objects as go
import polars as pl

from fxtlab.manager.broker import BrokerConfig, Policy, simulate_episode
from fxtlab.manager.market import MarketData
from fxtlab.manager.metrics import daily_r

from .study import RANDOM, REAL, BaselineResults

__all__ = ["proposals_chart", "equity", "r_distribution", "vs_random", "year_heatmap", "episode_chart"]

LONG, SHORT = "#2a9d8f", "#e76f51"


def proposals_chart(md: MarketData, props: pl.DataFrame, start: datetime, days: float = 5) -> go.Figure:
    end = start + timedelta(days=days)
    h = md.hours.filter(pl.col("time").is_between(start, end))
    p = props.filter(pl.col("time").is_between(start, end) & (pl.col("symbol") == md.symbol))
    fig = go.Figure(go.Candlestick(x=h["time"], open=h["mid_open"], high=h["mid_high"], low=h["mid_low"],
                                   close=h["mid_close"], name=md.symbol, showlegend=False))
    for side, color, sym, name in ((1, LONG, "triangle-up", "long"), (-1, SHORT, "triangle-down", "short")):
        q = p.filter(pl.col("side") == side)
        if q.height:
            px = h.join(q.select((pl.col("time") - timedelta(hours=1)).alias("time")), on="time")["mid_close"]
            fig.add_scatter(x=q["time"], y=px, mode="markers", marker={"symbol": sym, "size": 12, "color": color}, name=name)
            fig.add_scatter(x=q["time"], y=q["stop_loss"], mode="markers", marker={"symbol": "line-ew-open",
                            "size": 14, "color": color}, name=f"{name} stop")
    fig.update_layout(title=f"{md.symbol}: proposals {start:%Y-%m-%d} + {days:g} days", xaxis_rangeslider_visible=False,
                      height=450)
    return fig


def equity(res: BaselineResults, kind: str = REAL) -> go.Figure:
    d = daily_r(res.episodes.filter(pl.col("kind") == kind))
    fig = go.Figure()
    for pol in sorted(d["policy"].unique().to_list()):
        q = d.filter(pl.col("policy") == pol)
        fig.add_scatter(x=q["date"], y=q["cum_r"], mode="lines", name=pol)
    fig.update_layout(title=f"cumulative net R ({kind} proposals, all symbols)", yaxis_title="R", height=450)
    return fig


def r_distribution(res: BaselineResults, clip: float = 6.0) -> go.Figure:
    e = res.episodes.filter(pl.col("accepted")).with_columns(pl.col("net_r").clip(-clip, clip))
    fig = go.Figure()
    for kind, color in ((REAL, LONG), (RANDOM, "#999999")):
        q = e.filter(pl.col("kind") == kind)
        fig.add_box(x=q["policy"], y=q["net_r"], name=kind, marker_color=color, boxmean=True)
    fig.update_layout(boxmode="group", title=f"net R per trade (clipped at ±{clip:g})", yaxis_title="R", height=450)
    return fig


def vs_random(res: BaselineResults) -> go.Figure:
    from fxtlab.manager.metrics import summarize
    per = summarize(res.episodes, by=("kind", "source_id", "policy"))
    real = per.filter(pl.col("kind") == REAL)
    rnd = per.filter(pl.col("kind") == RANDOM)
    fig = go.Figure()
    fig.add_bar(x=real["policy"], y=real["net_r"], name="real", marker_color=LONG)
    fig.add_scatter(x=rnd["policy"], y=rnd["net_r"], mode="markers", name="random seeds",
                    marker={"color": "#555555", "size": 9, "symbol": "x"})
    fig.update_layout(title="net R per trade: real proposals vs random seeds", yaxis_title="R", height=420)
    return fig


def year_heatmap(res: BaselineResults, kind: str = REAL) -> go.Figure:
    t = res.by("year", kind).pivot(on="year", index="policy", values="net_r").sort("policy")
    years = [c for c in t.columns if c != "policy"]
    z = t.select(years).to_numpy()
    m = float(abs(pl.Series(z.ravel()).drop_nans().drop_nulls()).max() or 1.0)
    fig = go.Figure(go.Heatmap(z=z, x=years, y=t["policy"], colorscale="RdBu", zmid=0, zmin=-m, zmax=m,
                               text=[[f"{v:+.2f}" for v in row] for row in z], texttemplate="%{text}"))
    fig.update_layout(title=f"net R per trade by year ({kind})", height=60 + 40 * t.height)
    return fig


def episode_chart(md: MarketData, prop: Mapping[str, Any], policy: Policy, broker: BrokerConfig,
                  pad_minutes: int = 120) -> go.Figure:
    """ Re-simulate one proposal with steps and draw it on minute bars (exit-side quote). """
    ep = simulate_episode(prop, md, policy, broker, record_steps=True)
    s = ep.summary
    if not s["accepted"]:
        raise ValueError(f"proposal was declined ({s['decline_reason']})")
    side = s["side"]
    t0 = datetime.fromtimestamp(s["entry_time"] / 1e6, tz=prop["time"].tzinfo)
    t1 = datetime.fromtimestamp(s["exit_time"] / 1e6, tz=prop["time"].tzinfo)
    w = md.minutes.filter(pl.col("time").is_between(t0 - timedelta(minutes=pad_minutes),
                                                   t1 + timedelta(minutes=pad_minutes)))
    q = "bid" if side > 0 else "ask"
    fig = go.Figure(go.Candlestick(x=w["time"], open=w[f"{q}_open"], high=w[f"{q}_high"], low=w[f"{q}_low"],
                                   close=w[f"{q}_close"], name=f"{q} (exit side)", showlegend=True))
    st = pl.DataFrame(ep.steps)
    if st.height:
        times = [datetime.fromtimestamp(x / 1e6, tz=t0.tzinfo) for x in st["time"]]
        stop = s["entry_price"] + side * st["stop_r"] * s["r_price"]
        fig.add_scatter(x=times, y=stop, mode="lines", line={"shape": "hv", "color": SHORT, "dash": "dot"},
                        name="stop at each decision")
    fig.add_hline(y=s["stop_price"], line={"color": SHORT, "width": 1}, annotation_text="initial stop")
    if s["take_profit"] is not None:
        fig.add_hline(y=s["take_profit"], line={"color": LONG, "width": 1}, annotation_text="take-profit")
    f = pl.DataFrame(ep.fills)
    ft = [datetime.fromtimestamp(x / 1e6, tz=t0.tzinfo) for x in f["time"]]
    fig.add_scatter(x=ft, y=f["price"], mode="markers+text", text=f["kind"], textposition="top center",
                    marker={"size": 11, "color": "black", "symbol": "diamond"}, name="fills")
    fig.update_layout(title=f"{md.symbol} {'long' if side > 0 else 'short'} {t0:%Y-%m-%d %H:%M} · {policy.name} · "
                            f"{s['net_r']:+.2f} R ({s['exit_reason']})", xaxis_rangeslider_visible=False, height=480)
    return fig
