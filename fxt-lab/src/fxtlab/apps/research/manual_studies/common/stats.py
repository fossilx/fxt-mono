#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
research group `manual_studies`: statistics (numpy only)

    lo, hi = wilson(k, n)                         binomial CI for a rate
    r = agreement_test(signal, outcome, ...)      P(sign(outcome) == sign(signal)) vs a shuffled-date null
    r = corr_test(x, y, ...)                      Spearman correlation vs a shuffled-date null
    q = bh_adjust(p)                              Benjamini-Hochberg q-values
    auc(y, score)                                 rank AUC, 0.5 = no skill
    w = fit_logistic(X, y), predict_logistic(w, X)
    mean_test(x)                                  mean, t, normal-approx two-sided p

The shuffled-date null keeps the outcome's own distribution (drift, fat tails,
ties) and only breaks its link to the pre-event signal, which is why it is
used instead of a plain test against 50%.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

__all__ = [
    "wilson", "norm_sf", "TestResult", "agreement_test", "corr_test", "mean_test", "bh_adjust",
    "rankdata", "spearman", "auc", "fit_logistic", "predict_logistic",
]


def wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float]:
    """ Wilson score interval for k successes out of n (nan, nan when n == 0). """
    if n <= 0:
        return math.nan, math.nan
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def norm_sf(z: float) -> float:
    """ P(Z > z) for a standard normal. """
    return 0.5 * math.erfc(z / math.sqrt(2))


@dataclass(frozen=True)
class TestResult:
    n: int
    stat: float       # the observed statistic (rate, correlation, mean)
    base: float       # what the null expects (mean of the shuffled stats, or 0)
    effect: float     # stat - base
    p: float          # two-sided
    lo: float = math.nan  # CI on stat, when there is one
    hi: float = math.nan


def _perm_p(obs: float, null: np.ndarray) -> float:
    base = float(null.mean())
    extreme = np.abs(null - base) >= abs(obs - base) - 1e-12
    return float((1 + extreme.sum()) / (1 + len(null)))


def agreement_test(signal: np.ndarray, outcome: np.ndarray, *, n_shuffles: int = 200,
                   rng: np.random.Generator | None = None) -> TestResult:
    """ Rate at which the outcome's sign matches the signal's sign, on rows where both are non-zero.

        Null: the same signals against outcomes shuffled across rows (dates).
    """
    s, o = np.sign(np.asarray(signal, float)), np.sign(np.asarray(outcome, float))
    ok = (s != 0) & (o != 0) & np.isfinite(s) & np.isfinite(o)
    s, o = s[ok], o[ok]
    n = len(s)
    if n < 10:
        return TestResult(n, math.nan, math.nan, math.nan, math.nan)
    rng = rng or np.random.default_rng(0)
    k = int((s == o).sum())
    rate = k / n
    null = np.array([(s == rng.permutation(o)).mean() for _ in range(n_shuffles)])
    lo, hi = wilson(k, n)
    base = float(null.mean())
    return TestResult(n, rate, base, rate - base, _perm_p(rate, null), lo, hi)


def rankdata(x: np.ndarray) -> np.ndarray:
    """ Average ranks (ties share the mean rank). """
    x = np.asarray(x, float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x))
    ranks[order] = np.arange(len(x), dtype=float)
    _, inv, counts = np.unique(x, return_inverse=True, return_counts=True)
    sums = np.bincount(inv, weights=ranks)
    return sums[inv] / counts[inv]


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    rx, ry = rankdata(x), rankdata(y)
    if rx.std() == 0 or ry.std() == 0:
        return math.nan
    return float(np.corrcoef(rx, ry)[0, 1])


def corr_test(x: np.ndarray, y: np.ndarray, *, n_shuffles: int = 200,
              rng: np.random.Generator | None = None) -> TestResult:
    """ Spearman correlation; null from y shuffled across rows. """
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    n = len(x)
    if n < 10:
        return TestResult(n, math.nan, math.nan, math.nan, math.nan)
    rng = rng or np.random.default_rng(0)
    rx, ry = rankdata(x), rankdata(y)
    rx, ry = (rx - rx.mean()) / (rx.std() or 1), (ry - ry.mean()) / (ry.std() or 1)
    r = float((rx * ry).mean())
    null = np.array([(rx * rng.permutation(ry)).mean() for _ in range(n_shuffles)])
    se = 1 / math.sqrt(max(n - 3, 1))  # Fisher z interval
    z = math.atanh(max(min(r, 0.999999), -0.999999))
    return TestResult(n, r, float(null.mean()), r - float(null.mean()), _perm_p(r, null),
                      math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se))


def mean_test(x: np.ndarray) -> TestResult:
    """ Mean vs 0 with a normal-approx t test (fine for n in the hundreds). """
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 10:
        return TestResult(n, math.nan, 0.0, math.nan, math.nan)
    m, se = float(x.mean()), float(x.std(ddof=1) / math.sqrt(n))
    p = 2 * norm_sf(abs(m / se)) if se > 0 else math.nan
    return TestResult(n, m, 0.0, m, p, m - 1.96 * se, m + 1.96 * se)


def bh_adjust(p: np.ndarray) -> np.ndarray:
    """ Benjamini-Hochberg q-values (nan p-values stay nan and don't count toward m). """
    p = np.asarray(p, float)
    q = np.full(len(p), np.nan)
    ok = np.isfinite(p)
    m = int(ok.sum())
    if m == 0:
        return q
    idx = np.where(ok)[0]
    order = idx[np.argsort(p[idx])]
    ranked = p[order] * m / np.arange(1, m + 1)
    q[order] = np.minimum(1.0, np.minimum.accumulate(ranked[::-1])[::-1])
    return q


def auc(y: np.ndarray, score: np.ndarray) -> float:
    """ Probability a random positive scores above a random negative (y in {0, 1}). """
    y, score = np.asarray(y, float), np.asarray(score, float)
    pos, neg = y == 1, y == 0
    n1, n0 = int(pos.sum()), int(neg.sum())
    if n1 == 0 or n0 == 0:
        return math.nan
    r = rankdata(score)
    # rankdata is 0-based: the sum of positive ranks minus its minimum, over all pairs
    return float((r[pos].sum() - n1 * (n1 - 1) / 2) / (n1 * n0))


def fit_logistic(X: np.ndarray, y: np.ndarray, *, l2: float = 1.0, iters: int = 50) -> np.ndarray:
    """ L2-regularised logistic regression by Newton steps; X without an intercept column.

        Returns weights with the intercept first. Standardise X first if the
        columns have different scales (the penalty treats them alike).
    """
    X = np.column_stack([np.ones(len(X)), np.asarray(X, float)])
    y = np.asarray(y, float)
    w = np.zeros(X.shape[1])
    pen = np.full(X.shape[1], l2)
    pen[0] = 0.0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        g = X.T @ (p - y) + pen * w
        H = (X * (p * (1 - p))[:, None]).T @ X + np.diag(pen) + 1e-9 * np.eye(len(w))
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def predict_logistic(w: np.ndarray, X: np.ndarray) -> np.ndarray:
    z = w[0] + np.asarray(X, float) @ w[1:]
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))
