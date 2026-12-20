#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.components.labelers.triple_barrier.side`

Turning a side-agnostic touch into a label for one side (v1's `Labels.with_side`):

    side     = side rule applied to direction
    outcome  = favourable barrier (upper for a long, lower for a short) -> pt,
               the other barrier -> sl, vertical -> timeout; insufficient stays
    meta     = pt -> 1, sl -> 0, timeout -> 0 (1 if timeout_positive_is_win and the
               side-adjusted return > 0), insufficient -> null
    target   = meta (binary) | outcome index sl=0 timeout=1 pt=2 (multiclass) |
               side-adjusted return (regression)
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import polars as pl

__all__ = ["OUTCOME_CLASSES", "side_labels"]

#: multiclass target order (index = class id)
OUTCOME_CLASSES = ("sl", "timeout", "pt")


def side_labels(touches: pl.DataFrame, side: pl.Expr, *, target: str,
                timeout_positive_is_win: bool) -> pl.DataFrame:
    """ touches (see touch.first_touches) -> labels core columns + extras. """
    f = touches.rename({"ret": "touch_ret"}).with_columns(side.alias("side"))
    favorable = pl.when(pl.col("side") == 1).then(pl.lit("upper")).otherwise(pl.lit("lower"))
    f = f.with_columns(
        pl.when(pl.col("touch") == "vertical").then(pl.lit("timeout"))
        .when(pl.col("touch") == favorable).then(pl.lit("pt"))
        .when(pl.col("touch").is_in(["upper", "lower"])).then(pl.lit("sl"))
        .otherwise(pl.col("touch")).alias("outcome"),
        (pl.col("side").cast(pl.Float64) * pl.col("touch_ret")).alias("ret"),
    )
    win_timeout = pl.lit(timeout_positive_is_win) & (pl.col("ret") > 0)
    f = f.with_columns(
        pl.when(pl.col("outcome") == "pt").then(1)
        .when(pl.col("outcome") == "sl").then(0)
        .when(pl.col("outcome") == "timeout").then(pl.when(win_timeout).then(1).otherwise(0))
        .cast(pl.Int8).alias("meta_label"),
        pl.when(pl.col("touch") == "insufficient_data").then(pl.lit("insufficient_data"))
        .otherwise(pl.lit("ok")).alias("status"),
    )
    if target == "meta":
        tgt = pl.col("meta_label")
    elif target == "outcome":
        tgt = pl.col("outcome").replace_strict(
            {name: i for i, name in enumerate(OUTCOME_CLASSES)}, default=None, return_dtype=pl.Int8)
    elif target == "return":
        tgt = pl.col("ret")
    else:
        raise ValueError(f"unknown target {target!r}")
    f = f.with_columns(tgt.alias("target"))

    core = ["event_id", "t0", "side", "t1", "ret", "target", "status", "reason"]
    extras = ["direction", "price_t0", "touch", "outcome", "meta_label", "exit_price", "touch_ret",
              "hours_to_exit", "vol", "upper", "lower", "vertical_time"]
    return f.select(core + extras).sort("t0")
#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
