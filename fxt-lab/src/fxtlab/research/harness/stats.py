#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.harness.stats`

Probabilistic and deflated Sharpe ratios (Bailey & López de Prado), on the
daily P&L series of an evaluation (per-day Sharpe, T days, skew γ3, kurtosis γ4):

    PSR(SR*) = Φ( (SR − SR*) √(T−1) / √(1 − γ3·SR + (γ4−1)/4 · SR²) )
    SR0      = √V · ((1−γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e)))        γ = Euler–Mascheroni
    DSR      = PSR(SR0)

N = number of distinct trials so far; V = variance of the daily Sharpe across
those trials. With N = 1 (or V = 0), SR0 = 0 and DSR = PSR(0).
"""

from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np

__all__ = ["deflated_sharpe", "expected_max_sharpe", "moments", "psr"]

_N = NormalDist()
EULER_GAMMA = 0.5772156649015329


def moments(x: np.ndarray) -> tuple[float, float, float, int]:
    """ (daily Sharpe, skew, non-excess kurtosis, T). """
    x = np.asarray(x, dtype=np.float64)
    t = len(x)
    if t < 2 or x.std(ddof=1) == 0:
        return 0.0, 0.0, 3.0, t
    m, s = x.mean(), x.std(ddof=1)
    z = (x - m) / x.std(ddof=0)
    return float(m / s), float((z ** 3).mean()), float((z ** 4).mean()), t


def psr(x: np.ndarray, sr_star: float = 0.0) -> float | None:
    sr, g3, g4, t = moments(x)
    if t < 3:
        return None
    denom = 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2
    if denom <= 0:
        return None
    return float(_N.cdf((sr - sr_star) * math.sqrt(t - 1) / math.sqrt(denom)))


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """ Expected maximum daily Sharpe of `n_trials` skill-less trials with Sharpe variance `var_sr`. """
    if n_trials <= 1 or var_sr <= 0:
        return 0.0
    a = _N.inv_cdf(1 - 1 / n_trials)
    b = _N.inv_cdf(1 - 1 / (n_trials * math.e))
    return float(math.sqrt(var_sr) * ((1 - EULER_GAMMA) * a + EULER_GAMMA * b))


def deflated_sharpe(x: np.ndarray, n_trials: int, var_sr: float) -> tuple[float | None, float]:
    """ (DSR, SR0). """
    sr0 = expected_max_sharpe(n_trials, var_sr)
    return psr(x, sr0), sr0
