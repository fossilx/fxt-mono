#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.harness.metrics`

Classifier metrics (weighted with the model's sample weights, so a weighted
model is scored on what it fitted) and trading metrics (per unit of size).

    classifier   n, base_rate, mean_prob, log_loss, log_loss_prior, log_loss_skill, brier, auc
    trading      n_trades, turnover, gross_bp, cost_bp, net_bp, net_bp_total, hit_rate,
                 avg_hold_hours, sharpe_ann, max_dd_bp

`auc` is the weighted Mann–Whitney AUC. Sharpe is on daily P&L: each trade is
booked on its t1 date, every weekday in the period counts (flat days too), × √252.
Metrics that can't be computed (one class, no trades) are left out.
"""

from __future__ import annotations

import math

import numpy as np
import polars as pl

__all__ = ["classifier_metrics", "daily_pnl", "trading_metrics", "weighted_auc"]


def weighted_auc(y: np.ndarray, score: np.ndarray, w: np.ndarray) -> float | None:
    pos, neg = y == 1, y == 0
    if not pos.any() or not neg.any():
        return None
    order = np.argsort(score, kind="mergesort")
    s, yy, ww = score[order], y[order], w[order]
    # ties: give half credit; group by score
    auc_num = 0.0
    neg_below = 0.0
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1] == s[i]:
            j += 1
        wp = ww[i:j + 1][yy[i:j + 1] == 1].sum()
        wn = ww[i:j + 1][yy[i:j + 1] == 0].sum()
        auc_num += wp * (neg_below + 0.5 * wn)
        neg_below += wn
        i = j + 1
    return float(auc_num / (w[pos].sum() * w[neg].sum()))


def classifier_metrics(y: np.ndarray, prob: np.ndarray, w: np.ndarray, prior: float) -> dict[str, float]:
    if len(y) == 0:
        return {}
    eps = 1e-12
    p = np.clip(prob, eps, 1 - eps)
    ll = float(np.average(-(y * np.log(p) + (1 - y) * np.log(1 - p)), weights=w))
    q = min(max(prior, eps), 1 - eps)
    ll0 = float(np.average(-(y * math.log(q) + (1 - y) * math.log(1 - q)), weights=w))
    out = {"n": float(len(y)), "base_rate": float(np.average(y, weights=w)),
           "mean_prob": float(np.average(prob, weights=w)), "log_loss": ll, "log_loss_prior": ll0,
           "log_loss_skill": 1 - ll / ll0 if ll0 > 0 else 0.0,
           "brier": float(np.average((prob - y) ** 2, weights=w))}
    if (auc := weighted_auc(y, prob, w)) is not None:
        out["auc"] = auc
    return out


def daily_pnl(trades: pl.DataFrame) -> pl.DataFrame:
    """ Net P&L per weekday (booked on the t1 date; weekend exits -> next Monday), zeros included. """
    t = trades.filter(pl.col("size") > 0).select(pl.col("t1").dt.date().alias("day"), "net")
    if t.height == 0:
        return pl.DataFrame({"day": [], "net": []}, schema={"day": pl.Date, "net": pl.Float64})
    t = t.with_columns(pl.col("day").dt.add_business_days(0, roll="forward"))
    days = pl.date_range(t["day"].min(), t["day"].max(), "1d", eager=True)
    days = days.filter(days.dt.weekday() <= 5)
    agg = t.group_by("day").agg(pl.col("net").sum())
    return pl.DataFrame({"day": days}).join(agg, on="day", how="left").fill_null(0.0).sort("day")


def trading_metrics(trades: pl.DataFrame) -> dict[str, float]:
    t = trades.filter(pl.col("size") > 0)
    if t.height == 0:
        return {"n_trades": 0.0}
    size = t["size"].sum()
    hold = (t["t1"] - t["t0"]).dt.total_minutes().mean() / 60
    out = {"n_trades": float(t.height), "turnover": float(size),
           "gross_bp": float(t["gross"].sum() / size * 1e4),
           "cost_bp": float((t["size"] * t["cost"]).sum() / size * 1e4),
           "net_bp": float(t["net"].sum() / size * 1e4),
           "net_bp_total": float(t["net"].sum() * 1e4),
           "hit_rate": float((t["net"] > 0).mean()),
           "avg_hold_hours": float(hold)}
    d = daily_pnl(trades)
    if d.height > 1 and d["net"].std() > 0:
        out["sharpe_ann"] = float(d["net"].mean() / d["net"].std() * math.sqrt(252))
    eq = d["net"].cum_sum()
    out["max_dd_bp"] = float((eq.cum_max() - eq).max() * 1e4) if d.height else 0.0
    return out
