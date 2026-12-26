"""
`fxtlab.research.components.models.logistic`: model/logistic@1.

Weighted L2 logistic regression, fitted with Newton's method (pure numpy,
deterministic). Inputs standardised with the training fold's weighted mean/std;
missing values -> the training mean. The intercept isn't penalised.
"""

from __future__ import annotations

import numpy as np
from pydantic import Field

from fxtlab.research.core import component

from .base import FitData, ModelConfig

__all__ = ["LogisticModel"]


@component(kind="model", name="logistic", version=1)
class LogisticModel(ModelConfig):
    """ L2-penalised logistic regression on standardised inputs. """

    l2: float = Field(0.01, ge=0, description="penalty on the slopes (standardised scale)")
    max_iter: int = Field(50, ge=1, description="Newton iterations")


@LogisticModel.implementation
def fit(data: FitData, cfg: LogisticModel):
    X, y = data.X, data.y
    w = data.w / data.w.mean() if len(data.w) and data.w.mean() > 0 else data.w
    mean = np.array([np.average(c[~np.isnan(c)], weights=w[~np.isnan(c)]) if (~np.isnan(c)).any() else 0.0
                     for c in X.T])
    std = np.sqrt(np.array([np.average((c[~np.isnan(c)] - m) ** 2, weights=w[~np.isnan(c)])
                            if (~np.isnan(c)).any() else 1.0 for c, m in zip(X.T, mean, strict=True)]))
    std[~(std > 0)] = 1.0

    def design(M: np.ndarray) -> np.ndarray:
        Z = np.where(np.isnan(M), mean, M)
        return np.column_stack([np.ones(len(Z)), (Z - mean) / std])

    A = design(X)
    beta = np.zeros(A.shape[1])
    pen = np.full(A.shape[1], cfg.l2)
    pen[0] = 0.0
    n = w.sum() if w.sum() > 0 else 1.0
    for _ in range(cfg.max_iter):
        p = 1 / (1 + np.exp(-A @ beta))
        grad = A.T @ (w * (p - y)) / n + pen * beta
        H = (A * (w * p * (1 - p))[:, None]).T @ A / n + np.diag(pen) + 1e-9 * np.eye(len(beta))
        step = np.linalg.solve(H, grad)
        beta -= step
        if np.max(np.abs(step)) < 1e-10:
            break

    def predict(M: np.ndarray) -> dict[str, np.ndarray]:
        return {"prob": 1 / (1 + np.exp(-design(M) @ beta))}
    predict.coef = dict(zip(("intercept", *data.names), beta.tolist(), strict=True))  # type: ignore[attr-defined]
    return predict
