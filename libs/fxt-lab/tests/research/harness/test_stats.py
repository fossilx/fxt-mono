from __future__ import annotations

import numpy as np

from fxtlab.research.harness.stats import deflated_sharpe, expected_max_sharpe, moments, psr


def test_psr_and_dsr():
    rng = np.random.default_rng(0)
    good = rng.normal(0.001, 0.01, 1000)
    flat = rng.normal(0.0, 0.01, 1000)
    assert psr(good) > 0.9 and 0.05 < psr(flat) < 0.95
    sr, g3, g4, t = moments(good)
    assert t == 1000 and abs(g4 - 3) < 0.5
    assert expected_max_sharpe(1, 0.01) == 0.0
    assert 0 < expected_max_sharpe(10, 0.001) < expected_max_sharpe(100, 0.001)
    dsr1, sr0_1 = deflated_sharpe(good, 1, 0.001)
    dsr50, sr0_50 = deflated_sharpe(good, 50, 0.001)
    assert sr0_1 == 0 and dsr1 == psr(good) and dsr50 < dsr1 and sr0_50 > 0
