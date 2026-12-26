#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
manual/p02_change_points: where did the regime (trend or volatility) change?

Two families, and the difference matters more than the method:

ONLINE (causal, usable in a test as-is)

    r   = np.diff(np.log(close))
    run = bocpd(r, hazard=1/250)          # per bar: map_rl, mean_rl, p_recent
    cps = online_changes(run, min_drop=20)

    Bayesian online change point detection (Adams & MacKay 2007), Normal-Gamma
    model: a change in the mean *or* the variance of the input starts a new
    run. At each bar it gives the posterior over "bars since the last change"
    (run length) using data up to that bar only. A change is *detected* when
    the most likely run length collapses; it is *located* `map_rl` bars back.
    Detection lag is the price of being causal.

OFFLINE (looks at the whole series; for describing history, not for signals)

    segs = binseg(r, cost="meanvar", penalty=3)       # volatility/mean regimes of returns
    segs = binseg(log_close, cost="linear", penalty=3) # piecewise-linear trends of price

    Binary segmentation: split where the cost drops most, recurse, stop when
    the gain is < penalty x log(n). A break found at bar k used bars after k
    to find it, so never trade on it at k. Use it to label history (e.g. what
    BOCPD should have found) and to measure BOCPD's lag.

`fxtlab.research.components.samplers.CusumSampler` is the third, simplest
online method (and already plugs into the pipeline).
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

from dataclasses import dataclass
from math import lgamma, log, pi

import numpy as np
import polars as pl
import itertools

__all__ = ["NormalGamma", "bocpd", "online_changes", "binseg", "segments_frame"]


#!================================================================================(80)
#! online: BOCPD
#!--------------------------------------------------------------------------------(80)
@dataclass(frozen=True)
class NormalGamma:
    """ Prior for the mean/precision of each run. `beta0/alpha0` ~ the prior variance. """
    mu0: float = 0.0
    kappa0: float = 1.0
    alpha0: float = 1.0
    beta0: float = 1.0

    @classmethod
    def from_warmup(cls, x: np.ndarray, n: int = 100, strength: float = 1.0) -> NormalGamma:
        """ Prior centred on the first `n` values (mean 0 assumed, variance from them). """
        v = float(np.var(x[:n])) if len(x) else 1.0
        return cls(mu0=0.0, kappa0=strength, alpha0=1.0 + strength, beta0=max(v, 1e-18) * strength)


def _student_logpdf(x: float, mu, kappa, alpha, beta, lg_norm) -> np.ndarray:
    """ Student-t predictive; `lg_norm` = lgamma((df+1)/2) - lgamma(df/2), precomputed per run length. """
    df = 2 * alpha
    scale2 = beta * (kappa + 1) / (alpha * kappa)
    z = (x - mu) ** 2 / (df * scale2)
    return lg_norm - 0.5 * np.log(df * pi * scale2) - (df + 1) / 2 * np.log1p(z)


def bocpd(
    x: np.ndarray,
    hazard: float = 1 / 250,
    prior: NormalGamma | None = None,
    max_run: int = 1000,
    recent: int = 5,
) -> pl.DataFrame:
    """ Run-length posterior summaries per input value (causal).

        map_rl     most likely run length after seeing x[t]
        mean_rl    expected run length
        p_recent   P(run length < `recent`): mass on "a change just happened"
    """
    x = np.asarray(x, dtype=float)
    pr = prior or NormalGamma.from_warmup(x)
    log_h, log_1h = log(hazard), log(1 - hazard)
    # alpha at run length k is alpha0 + k/2, so the gamma terms depend on k only
    a_k = pr.alpha0 + 0.5 * np.arange(max_run + 1)
    lg_norm = np.array([lgamma(a + 0.5) - lgamma(a) for a in a_k])

    log_r = np.array([0.0])                                  # log P(run length) before x[0]
    mu = np.array([pr.mu0]); kappa = np.array([pr.kappa0])
    alpha = np.array([pr.alpha0]); beta = np.array([pr.beta0])

    n = len(x)
    map_rl = np.empty(n, dtype=np.int64)
    mean_rl = np.empty(n)
    p_recent = np.empty(n)
    for t, xt in enumerate(x):
        lp = _student_logpdf(xt, mu, kappa, alpha, beta, lg_norm[:len(mu)])
        growth = log_r + lp + log_1h
        cp = np.logaddexp.reduce(log_r + lp + log_h)
        log_r = np.concatenate([[cp], growth])
        log_r -= np.logaddexp.reduce(log_r)

        # posterior params: a fresh run (prior) + every existing run updated with xt
        mu_n = (kappa * mu + xt) / (kappa + 1)
        beta_n = beta + kappa * (xt - mu) ** 2 / (2 * (kappa + 1))
        mu = np.concatenate([[pr.mu0], mu_n])
        kappa = np.concatenate([[pr.kappa0], kappa + 1])
        alpha = np.concatenate([[pr.alpha0], alpha + 0.5])
        beta = np.concatenate([[pr.beta0], beta_n])

        if len(log_r) > max_run:                             # fold the tail into the last run
            log_r = np.concatenate([log_r[:max_run - 1], [np.logaddexp.reduce(log_r[max_run - 1:])]])
            mu, kappa, alpha, beta = (a[:max_run] for a in (mu, kappa, alpha, beta))

        p = np.exp(log_r)
        map_rl[t] = int(np.argmax(p))
        mean_rl[t] = float((p * np.arange(len(p))).sum())
        p_recent[t] = float(p[:recent].sum())
    return pl.DataFrame({"t": np.arange(n), "map_rl": map_rl, "mean_rl": mean_rl, "p_recent": p_recent})


def online_changes(run: pl.DataFrame, min_drop: int = 20) -> pl.DataFrame:
    """ Changes from a `bocpd` frame: bars where `map_rl` fell by at least `min_drop`.

        detect_t    the bar where it was seen (usable from here on)
        cp_t        where it is placed: detect_t - map_rl
        lag         detect_t - cp_t
    """
    rl = run["map_rl"].to_numpy()
    prev = np.concatenate([[0], rl[:-1]])
    hit = np.flatnonzero(prev - rl >= min_drop)
    return pl.DataFrame({
        "detect_t": hit.astype(np.int64), "cp_t": (hit - rl[hit]).astype(np.int64),
        "lag": rl[hit].astype(np.int64),
    })


#!================================================================================(80)
#! offline: binary segmentation
#!--------------------------------------------------------------------------------(80)
class _Cost:
    """ Segment cost in O(1) from prefix sums. `meanvar`: n log var. `linear`: n log(SSE/n) of a line fit. """

    def __init__(self, x: np.ndarray, kind: str):
        if kind not in ("meanvar", "linear"):
            raise ValueError("cost must be 'meanvar' or 'linear'")
        self.kind = kind
        t = np.arange(len(x), dtype=float)
        z = lambda a: np.concatenate([[0.0], np.cumsum(a)])
        self.s1, self.s2 = z(x), z(x * x)
        self.st, self.stt, self.sty = z(t), z(t * t), z(t * x)
        self.floor = 1e-12 * max(float(np.var(x)), 1e-300)

    def __call__(self, a: int, b: int) -> float:              # segment x[a:b]
        n = b - a
        sy, syy = self.s1[b] - self.s1[a], self.s2[b] - self.s2[a]
        if self.kind == "meanvar":
            var = syy / n - (sy / n) ** 2
            return n * log(max(var, self.floor))
        st, stt, sty = self.st[b] - self.st[a], self.stt[b] - self.stt[a], self.sty[b] - self.sty[a]
        sxx = stt - st * st / n
        sxy = sty - st * sy / n
        syy_c = syy - sy * sy / n
        sse = syy_c - (sxy * sxy / sxx if sxx > 0 else 0.0)
        return n * log(max(sse / n, self.floor))


def binseg(x: np.ndarray, cost: str = "meanvar", penalty: float = 3.0, min_size: int = 24,
           max_cps: int = 50) -> list[int]:
    """ Offline change points (sorted bar indices where a new segment starts). LOOKS AHEAD. """
    x = np.asarray(x, dtype=float)
    c = _Cost(x, cost)
    pen = penalty * log(max(len(x), 2))
    cps: list[int] = []
    stack = [(0, len(x))]
    while stack and len(cps) < max_cps:
        a, b = stack.pop()
        if b - a < 2 * min_size:
            continue
        whole = c(a, b)
        best_k, best_gain = None, pen
        for k in range(a + min_size, b - min_size + 1):
            gain = whole - c(a, k) - c(k, b)
            if gain > best_gain:
                best_k, best_gain = k, gain
        if best_k is not None:
            cps.append(best_k)
            stack += [(a, best_k), (best_k, b)]
    return sorted(cps)


def segments_frame(x: np.ndarray, cps: list[int]) -> pl.DataFrame:
    """ One row per segment: start, end (exclusive), n, mean, std, slope (per bar). """
    x = np.asarray(x, dtype=float)
    bounds = [0, *cps, len(x)]
    rows = []
    for a, b in itertools.pairwise(bounds):
        seg = x[a:b]
        slope = float(np.polyfit(np.arange(b - a), seg, 1)[0]) if b - a > 1 else 0.0
        rows.append({"start": a, "end": b, "n": b - a, "mean": float(seg.mean()),
                     "std": float(seg.std()), "slope": slope})
    return pl.DataFrame(rows)
