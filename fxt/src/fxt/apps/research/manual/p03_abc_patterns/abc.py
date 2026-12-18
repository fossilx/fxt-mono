#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p03_abc_patterns: basic Elliott A-B-C corrections from zigzag pivots

    piv = zigzag(bars, atr_mult=3)
    abc = find_abc(piv)                 # every 4-pivot window that passes the rules, scored

Four consecutive pivots p0 -> p1 -> p2 -> p3 give legs A = p1-p0, B = p2-p1,
C = p3-p2 (they alternate in sign, since zigzag pivots alternate). A zigzag
correction (5-3-5 in Elliott terms, but here only the price shape is checked):

    b_ratio = |B| / |A|   in [b_min, b_max]      default 0.382 .. 0.886
                                                  (B retraces part of A, never all of it)
    c_ratio = |C| / |A|   in [c_min, c_max]      default 0.618 .. 1.618
    C ends beyond A's end                         (p3 below p1 for a down ABC)

and, optionally, a prior move into p0 at least `prior_min` x |A| in the
other direction (a correction corrects something).

    direction     -1: A and C go down (a correction in an uptrend; expect up after C)
                  +1: A and C go up   (expect down after C)
    score         in (0, 1]: closeness of b_ratio to 0.5/0.618 and c_ratio to 1.0/1.618,
                  on a log scale. A ranking, not a probability.
    confirm_idx   p3's confirmation bar: the earliest bar at which the pattern
                  is complete AND known. Trade from here, never from p3.

Overlapping windows can both pass; a count is the analyst's choice, so
everything that passes is listed and ranked.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl

__all__ = ["AbcRules", "find_abc"]

B_TARGETS = (0.5, 0.618)
C_TARGETS = (1.0, 1.618)


@dataclass(frozen=True)
class AbcRules:
    b_min: float = 0.382
    b_max: float = 0.886
    c_min: float = 0.618
    c_max: float = 1.618
    c_beyond_a: bool = True
    prior_min: float | None = None      # e.g. 1.0: the move into p0 is at least |A|
    tol: float = 0.15                   # log-ratio width of the score's bumps


def _closeness(r: float, targets: tuple[float, ...], tol: float) -> float:
    return max(float(np.exp(-0.5 * (np.log(r / t) / tol) ** 2)) for t in targets)


def find_abc(pivots: pl.DataFrame, rules: AbcRules | None = None) -> pl.DataFrame:
    """ All A-B-C windows in a zigzag pivot table that pass `rules` (default `AbcRules()`; see module doc). """
    rules = rules or AbcRules()
    pr = pivots["price"].to_numpy()
    idx = pivots["idx"].to_numpy()
    cidx = pivots["confirm_idx"].to_numpy()
    times = pivots["time"]
    ctimes = pivots["confirm_time"]

    rows = []
    for k in range(len(pr) - 3):
        p0, p1, p2, p3 = pr[k:k + 4]
        a, b, c = p1 - p0, p2 - p1, p3 - p2
        if a == 0 or np.sign(a) == np.sign(b) or np.sign(b) == np.sign(c):
            continue
        br, cr = abs(b) / abs(a), abs(c) / abs(a)
        if not (rules.b_min <= br <= rules.b_max and rules.c_min <= cr <= rules.c_max):
            continue
        if rules.c_beyond_a and (p3 - p1) * np.sign(a) <= 0:
            continue
        prior = None
        if k >= 1:
            # size of the move into p0, positive when it ran opposite to A
            prior = float((p0 - pr[k - 1]) * -np.sign(a) / abs(a))
        if rules.prior_min is not None and (prior is None or prior < rules.prior_min):
            continue
        score = _closeness(br, B_TARGETS, rules.tol) * _closeness(cr, C_TARGETS, rules.tol)
        rows.append({
            "direction": int(np.sign(a)),
            "p0_idx": int(idx[k]), "p1_idx": int(idx[k + 1]), "p2_idx": int(idx[k + 2]), "p3_idx": int(idx[k + 3]),
            "p0": float(p0), "p1": float(p1), "p2": float(p2), "p3": float(p3),
            "b_ratio": float(br), "c_ratio": float(cr), "prior_ratio": prior,
            "score": float(score),
            "start_time": times[k], "end_time": times[k + 3],
            "confirm_idx": int(cidx[k + 3]), "confirm_time": ctimes[k + 3],
        })
    schema = {
        "direction": pl.Int8, "p0_idx": pl.Int64, "p1_idx": pl.Int64, "p2_idx": pl.Int64, "p3_idx": pl.Int64,
        "p0": pl.Float64, "p1": pl.Float64, "p2": pl.Float64, "p3": pl.Float64,
        "b_ratio": pl.Float64, "c_ratio": pl.Float64, "prior_ratio": pl.Float64, "score": pl.Float64,
        "start_time": times.dtype, "end_time": times.dtype, "confirm_idx": pl.Int64, "confirm_time": ctimes.dtype,
    }
    return pl.DataFrame(rows, schema=schema)
