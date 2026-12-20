#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.metrics`: summary tables from episodes

    summarize(eps)                          one row per policy
    summarize(eps, by=("policy", "year"))   per policy and year of the proposal
    exit_mix(eps)                           share of each exit reason per policy
    daily_r(eps)                            net R booked per exit day, per policy (for equity curves)
    clustered_mean(df, "net_r")             mean, standard error and t with trades grouped by week

Per-trade numbers are over accepted episodes; `net_r_per_prop` spreads them over
every proposal (declines count as 0), which is what decides between "take fewer
trades" and "manage them better".

`t_naive` treats trades as independent. Trades on one pair overlap in time and
share the same market moves, so it overstates significance; read it as an upper bound.
`clustered_mean` groups trades by the week they started in (trades never cross a
weekend), which accounts for overlap within a week.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Sequence

import math

import numpy as np
import polars as pl

__all__ = ["summarize", "exit_mix", "daily_r", "clustered_mean"]


def clustered_mean(df: pl.DataFrame, col: str, time_col: str = "time", every: str = "1w") -> tuple[float, float, float]:
    """ (mean, se, t) of `col`, with a cluster-robust standard error over `every` periods of `time_col`. """
    n = df.height
    if n < 2:
        return (float(df[col].mean()) if n else math.nan, math.nan, math.nan)
    m = float(df[col].mean())
    g = df.group_by(pl.col(time_col).dt.truncate(every)).agg(pl.col(col).sum().alias("s"), pl.len().alias("k"))
    resid = g["s"].to_numpy() - m * g["k"].to_numpy()
    c = g.height
    se = float(np.sqrt((resid ** 2).sum() * c / max(c - 1, 1)) / n)
    return m, se, (m / se if se > 0 else math.nan)


def summarize(eps: pl.DataFrame, by: Sequence[str] = ("policy",)) -> pl.DataFrame:
    by = list(by)
    df = eps.with_columns(pl.col("time").dt.year().alias("year")) if "year" in by else eps
    acc = pl.col("accepted")
    r = pl.col("net_r").filter(acc)
    win, loss = r.filter(r > 0), r.filter(r <= 0)
    return (
        df.group_by(by)
        .agg(
            pl.len().alias("proposals"),
            acc.sum().alias("trades"),
            acc.mean().alias("accept_rate"),
            pl.col("net_r").mean().alias("net_r_per_prop"),
            r.mean().alias("net_r"),
            r.sum().alias("total_r"),
            (r.mean() / r.std() * r.len().sqrt()).alias("t_naive"),
            pl.col("net_bp").filter(acc).mean().alias("net_bp"),
            pl.col("gross_bp").filter(acc).mean().alias("gross_bp"),
            pl.col("cost_bp").filter(acc).mean().alias("cost_bp"),
            (r > 0).mean().alias("hit_rate"),
            win.mean().alias("avg_win_r"),
            loss.mean().alias("avg_loss_r"),
            (win.mean() / -loss.mean()).alias("payoff"),
            r.max().alias("best_r"),
            pl.col("mfe_r").filter(acc).mean().alias("mfe_r"),
            pl.col("giveback_r").filter(acc).mean().alias("giveback_r"),
            (pl.col("minutes_held").filter(acc).mean() / 60).alias("hours_held"),
        )
        .sort(by)
    )


def exit_mix(eps: pl.DataFrame) -> pl.DataFrame:
    """ policy x exit_reason: count and share of accepted episodes. """
    return (
        eps.filter(pl.col("accepted"))
        .group_by("policy", "exit_reason").len()
        .with_columns((pl.col("len") / pl.col("len").sum().over("policy")).alias("share"))
        .sort("policy", "len", descending=[False, True])
    )


def daily_r(eps: pl.DataFrame) -> pl.DataFrame:
    """ policy, date, net_r (sum of trades exiting that day), cum_r. """
    return (
        eps.filter(pl.col("accepted"))
        .group_by("policy", pl.col("exit_time").dt.date().alias("date"))
        .agg(pl.col("net_r").sum())
        .sort("policy", "date")
        .with_columns(pl.col("net_r").cum_sum().over("policy").alias("cum_r"))
    )
