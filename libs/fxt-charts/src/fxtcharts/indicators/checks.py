"""Tries an indicator out before charts use it, for ones that a user wrote."""

from __future__ import annotations

from functools import cache

import numpy as np

from ..core.bars import Bars
from .base import Indicator, IndicatorError, _inputs, calculate, check_names


def check(cls: type[Indicator]) -> None:
    """Raise an IndicatorError that says what is wrong with it."""
    for name in ("id", "title", "short", "plots"):
        if not getattr(cls, name, None):
            raise IndicatorError(f"{cls.__name__} has no `{name}`.")
    try:
        _check(cls)
    except IndicatorError as exc:
        raise IndicatorError(f"{cls.title}: {exc}") from exc.__cause__


def _check(cls: type[Indicator]) -> None:
    try:
        check_names(cls)
        params = cls.Params()
        _inputs(cls.Params)
        cls.warmup(params)
    except Exception as exc:
        raise IndicatorError(f"{type(exc).__name__}: {exc}") from exc
    bars = _sample()
    whole = calculate(cls, bars, params)
    for n in (300, 451, len(bars) - 1):
        for key, values in calculate(cls, bars[slice(0, n)], params).items():
            if not np.allclose(values, whole[key][:n], rtol=1e-6, atol=1e-9, equal_nan=True):
                raise IndicatorError(f"'{key}' looks ahead: its earlier values change when new bars arrive. "
                                     "A value may only use its own bar and the ones before it.")
    for n in (0, 1, 5):                              # charts can begin with very few
        try:
            calculate(cls, bars[slice(0, n)], params)
        except IndicatorError as exc:
            raise IndicatorError(f"With only {n} bars: {exc}") from exc


@cache
def _sample() -> Bars:
    """Made-up hourly bars, always the same. Their swings grow, so new highs and lows keep coming."""
    n = 600
    random, at = np.random.default_rng(1), np.arange(n)
    close = np.round(1.1 + 0.0001 * at * np.sin(at / 9) + random.normal(0, 0.001, n), 5)
    open_ = np.concatenate(([1.1], close[:-1]))
    room = np.abs(random.normal(0, 0.0005, (2, n)))
    return Bars(1_704_153_600 + 3600 * np.arange(n), open_, np.maximum(open_, close) + room[0],
                np.minimum(open_, close) - room[1], close, random.integers(50, 5000, n).astype(float))
