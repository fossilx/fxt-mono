"""Building blocks: every function returns an array as long as its input, NaN until it has enough data."""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from ..core.bars import Bars


def source(bars: Bars, name: str) -> np.ndarray:
    o, h, l, c = bars.open, bars.high, bars.low, bars.close
    match name:
        case "hl2":
            return (h + l) / 2
        case "hlc3":
            return (h + l + c) / 3
        case "ohlc4":
            return (o + h + l + c) / 4
        case _:
            return getattr(bars, name)


def _rolling(x: np.ndarray, length: int, fn) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= length:
        out[length - 1:] = fn(sliding_window_view(x, length), axis=1)
    return out


def sma(x: np.ndarray, length: int) -> np.ndarray:
    return _rolling(x, length, np.mean)


def stdev(x: np.ndarray, length: int) -> np.ndarray:
    """Population standard deviation, as charting platforms use for Bollinger Bands."""
    return _rolling(x, length, np.std)


def highest(x: np.ndarray, length: int) -> np.ndarray:
    return _rolling(x, length, np.max)


def lowest(x: np.ndarray, length: int) -> np.ndarray:
    return _rolling(x, length, np.min)


def _smooth(x: np.ndarray, length: int, alpha: float) -> np.ndarray:
    """Exponential smoothing seeded with the average of the first `length` values."""
    out = np.full(len(x), np.nan)
    valid = np.flatnonzero(~np.isnan(x))
    if not len(valid) or len(x) - valid[0] < length:
        return out
    seed_at = int(valid[0]) + length - 1
    value = float(np.mean(x[valid[0]:seed_at + 1]))
    values = [value]
    for v in x[seed_at + 1:].tolist():
        value += alpha * (v - value)
        values.append(value)
    out[seed_at:] = values
    return out


def ema(x: np.ndarray, length: int) -> np.ndarray:
    return _smooth(x, length, 2 / (length + 1))


def rma(x: np.ndarray, length: int) -> np.ndarray:
    """Wilder's smoothing, used by RSI and ATR."""
    return _smooth(x, length, 1 / length)


def true_range(bars: Bars) -> np.ndarray:
    if not len(bars):
        return np.empty(0)
    before = np.r_[bars.close[0], bars.close[:-1]]
    return np.maximum(bars.high, before) - np.minimum(bars.low, before)
