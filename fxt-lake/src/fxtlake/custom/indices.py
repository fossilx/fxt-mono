#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlake.custom.indices

Equal-weighted currency indices: each currency against the equal-weighted basket of the
others, from pair closes.

    index_X = 100 * [ product over Y != X of  P_XY / ref_XY ] ^ (1 / (n-1))

P_XY is the mid price of X in Y, ref_XY the same price at the definition's reference
rates. So 100 means "worth what it was at the reference rates", and a move from 100 to 101
means X gained 1% on average (geometric) against the other currencies.

Method
------
A pair's log price is v_base - v_quote for unobserved currency values v. Per minute, solve
for v by least squares over the pairs that have a price, with sum(v) = 0. With every pair
present this equals the formula above exactly; with a pair missing it fills the hole from
the other pairs, which is off by no more than the pairs disagree (about fit_rms_bp).

It's solved on price *levels*, not accumulated returns, so a value depends only on that
minute's prices: years build independently and an error never carries forward. The same
idea on returns, with adjustable parameters, is in
fxtlab.apps.research.manual.common.strength (for experiments).

- A pair with no bar keeps its last close for up to `max_stale_min` minutes.
- A minute gets a row only if EVERY currency has at least `min_pairs` usable pairs. Dropping
  one currency would change the basket and make the other indices jump.

Columns
-------
    time            bar open time (the value is known at the bar's close)
    mid_open/high/low/close   the index. At 1MIN all four are the minute's closing value: the
                    pairs' highs happen at different moments, so a true one-minute high can't be
                    derived from bars. At 1HOUR they're real OHLC over the hour's minute closes.
    pairs           pairs used (1HOUR: the fewest in any minute)
    fit_rms_bp      how far the pairs are from agreeing, in bp (1HOUR: the worst minute).
                    Small for healthy quotes; a spike means a stale or bad price somewhere.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any, ClassVar, Self

import numpy as np
import polars as pl
from pydantic import Field, model_validator

from fxtlake.core.checks import Check
from fxtlake.schemas import BAR_OHLC, BAR_TIME

from .base import Agg, SeriesDef

__all__ = ["CurrencyIndexDef"]

PRICE_COLS = tuple(f"mid_{x}" for x in BAR_OHLC)
FIT_WARN_BP = 2.0        # median fit_rms_bp above this is worth a look


#!================================================================================(80)
#! solving
#!--------------------------------------------------------------------------------(80)
def solve_values(x: np.ndarray, legs: np.ndarray, n: int, min_pairs: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ Least-squares currency values per row.

        x      rows x pairs: log price of each pair, nan = missing
        legs   pairs x 2: (base, quote) position of each pair
        ->     v (rows x n, sum 0, nan where any currency has < min_pairs), pairs used, rms residual

        Rows with the same pairs present share one solution matrix, so each distinct
        pattern is inverted once and applied to all its rows.
    """
    design = np.zeros((len(legs), n))
    design[np.arange(len(legs)), legs[:, 0]] = 1.0
    design[np.arange(len(legs)), legs[:, 1]] = -1.0
    have = np.isfinite(x)
    v = np.full((len(x), n), np.nan)
    rms = np.full(len(x), np.nan)

    weights = 1 << np.arange(len(legs), dtype=np.int64)        # pattern -> one integer (< 63 pairs)
    codes, where = np.unique(have @ weights, return_inverse=True)
    order = np.argsort(where, kind="stable")
    bounds = np.searchsorted(where[order], np.arange(len(codes) + 1))
    for k in range(len(codes)):
        rows = order[bounds[k]:bounds[k + 1]]
        use = have[rows[0]]
        a = design[use]
        if not len(a) or np.abs(a).sum(axis=0).min() < min_pairs:
            continue
        b = x[np.ix_(rows, np.flatnonzero(use))]
        sol = b @ np.linalg.pinv(a).T                          # minimum norm = sums to 0
        v[rows] = sol
        rms[rows] = np.sqrt(((b - sol @ a.T) ** 2).mean(axis=1))
    return v, have.sum(axis=1), rms
#


#!================================================================================(80)
#! definition
#!--------------------------------------------------------------------------------(80)
class CurrencyIndexDef(SeriesDef):
    """ Equal-weighted index per currency (see the module doc). """
    TRANSFORM: ClassVar[tuple[str, int]] = ("currency_index_ew", 1)
    COLUMNS: ClassVar[dict[str, tuple[Any, Agg]]] = {
        "mid_open": (pl.Float64(), "first"), "mid_high": (pl.Float64(), "max"),
        "mid_low": (pl.Float64(), "min"),    "mid_close": (pl.Float64(), "last"),
        "pairs": (pl.UInt8(), "min"),        "fit_rms_bp": (pl.Float64(), "max"),
    }

    #: value of one unit of each currency in a common unit (USD). Only sets where 100 is.
    reference: dict[str, float]
    #: the pairs used (BASEQUOTE); must be every pair of the currencies, once
    pairs: tuple[str, ...]
    base: float = Field(default=100.0, gt=0)
    max_stale_min: int = Field(default=3, ge=0)
    min_pairs: int = Field(default=5, ge=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        ccy, n = set(self.reference), len(self.reference)
        if n < 3 or any(v <= 0 for v in self.reference.values()):
            raise ValueError("reference needs 3+ currencies with positive rates")
        got = [frozenset((p[:3], p[3:])) for p in self.pairs]
        want = {frozenset((a, b)) for a in ccy for b in ccy if a != b}
        if len(got) != len(set(got)) or set(got) != want:
            raise ValueError(f"pairs must be each of the {len(want)} pairs of {sorted(ccy)} exactly once")
        if not (n - 1) / 2 <= self.min_pairs <= n - 1:
            #! below half, the pairs left could split into two groups with no link between them
            raise ValueError(f"min_pairs must be between {(n - 1) / 2:g} and {n - 1} for {n} currencies")
        return self

    @property
    def input_symbols(self) -> tuple[str, ...]:
        return self.pairs

    @property
    def out_symbols(self) -> tuple[str, ...]:
        return tuple(self.reference)

    #! ---- build ----------------------------------------------------------------
    def _carried(self, closes: pl.DataFrame, pairs: list[str]) -> pl.DataFrame:
        """ Each pair's last close, if it's no older than max_stale_min. """
        limit, t = timedelta(minutes=self.max_stale_min), pl.col(BAR_TIME)
        return closes.select(BAR_TIME, *[
            pl.when(t - pl.when(pl.col(p).is_not_null()).then(t).forward_fill() <= limit)
            .then(pl.col(p).forward_fill()).alias(p) for p in pairs
        ])

    def compute(self, closes: pl.DataFrame) -> dict[str, pl.DataFrame]:
        ccy, n = list(self.reference), len(self.reference)
        pairs = [p for p in self.pairs if p in closes.columns]
        legs = np.array([(ccy.index(p[:3]), ccy.index(p[3:])) for p in pairs], dtype=np.int64)
        ref = np.log([self.reference[p[:3]] / self.reference[p[3:]] for p in pairs])
        price = self._carried(closes.sort(BAR_TIME), pairs).select(
            pl.col(pairs).cast(pl.Float64).fill_null(float("nan"))).to_numpy()
        v, used, rms = solve_values(np.log(price) - ref, legs, n, self.min_pairs)
        index = self.base * np.exp(v * n / (n - 1))           # n/(n-1): vs the OTHER currencies

        ok = np.isfinite(v).all(axis=1)
        time = closes.sort(BAR_TIME)[BAR_TIME].filter(pl.Series(ok))
        return {
            c: pl.DataFrame({BAR_TIME: time, **{col: index[ok, k] for col in PRICE_COLS},
                             "pairs": used[ok], "fit_rms_bp": rms[ok] * 1e4})
            .cast(dict(self.schema())).select(list(self.schema()))
            for k, c in enumerate(ccy)
        }

    #! ---- checks ---------------------------------------------------------------
    def method_checks(self, frames: Mapping[str, pl.DataFrame], closes: pl.DataFrame) -> list[Check]:
        ccy, g = list(self.reference), "index"

        def balanced(_):
            """ The indices are relative: their log moves cancel out. """
            logs = sum(np.log(frames[c]["mid_close"].to_numpy() / self.base) for c in ccy)
            worst = float(np.abs(logs).max()) if len(logs) else 0.0
            return worst < 1e-9, f"largest sum of logs {worst:.1e}"

        def closed_form(_):
            """ Rebuild from the formula in the module doc (no least squares), on the minutes
                where every pair has its own bar. """
            if any(p not in closes.columns for p in self.pairs):
                return False, "not every pair is there"
            full = closes.drop_nulls(list(self.pairs))
            worst = 0.0
            for c in ccy:
                terms = [
                    (1 if p[:3] == c else -1)
                    * (pl.col(p).log() - float(np.log(self.reference[p[:3]] / self.reference[p[3:]])))
                    for p in self.pairs if c in (p[:3], p[3:])
                ]
                want = full.select(BAR_TIME, (self.base * (pl.sum_horizontal(terms) / len(terms)).exp()).alias("want"))
                both = want.join(frames[c], on=BAR_TIME, how="left")
                if both["mid_close"].null_count():
                    return False, f"{c}: {both['mid_close'].null_count()} complete minutes have no row"
                worst = max(worst, float((both["mid_close"] / both["want"] - 1).abs().max() or 0.0))
            return worst < 1e-9, f"{full.height:,} minutes, largest difference {worst:.1e}"

        def fit(_):
            med = float(frames[ccy[0]]["fit_rms_bp"].median() or 0.0)
            return med < FIT_WARN_BP, f"median fit_rms {med:.3f} bp, max {frames[ccy[0]]['fit_rms_bp'].max():.2f}"

        return [
            Check("indices balance out", balanced, group=g),
            Check("matches the closed-form index", closed_form, group=g),
            Check(f"pairs agree (median fit < {FIT_WARN_BP:g} bp)", fit, group=g, warn_only=True),
        ]
#-
