"""The bundled indicators."""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, Field

from .base import SOURCES, Fill, Indicator, Level, Plot, register
from .math import ema, highest, lowest, rma, sma, source, stdev, true_range


def _length(default: int, title: str = "Length"):
    return Field(default, ge=1, le=1000, title=title)


def _color(default: str, title: str = "Color"):
    return Field(default, title=title, json_schema_extra={"color": True})


@register
class SMA(Indicator):
    id, title, short, overlay = "sma", "Simple Moving Average", "SMA", True
    plots = (Plot("ma", "SMA", "$color", width=2),)

    class Params(BaseModel):
        length: int = _length(20)
        source: SOURCES = "close"
        color: str = _color("#f0b429")

    @staticmethod
    def warmup(p):
        return p.length

    @staticmethod
    def compute(bars, p):
        return {"ma": sma(source(bars, p.source), p.length)}


@register
class EMA(Indicator):
    id, title, short, overlay = "ema", "Exponential Moving Average", "EMA", True
    plots = (Plot("ma", "EMA", "$color", width=2),)

    class Params(BaseModel):
        length: int = _length(50)
        source: SOURCES = "close"
        color: str = _color("#a78bfa")

    @staticmethod
    def warmup(p):
        return 12 * p.length

    @staticmethod
    def compute(bars, p):
        return {"ma": ema(source(bars, p.source), p.length)}


@register
class BollingerBands(Indicator):
    id, title, short, overlay = "bbands", "Bollinger Bands", "BB", True
    plots = (Plot("basis", "Basis", "$color", style="dashed"),
             Plot("upper", "Upper", "$color"),
             Plot("lower", "Lower", "$color"))
    fills = (Fill("upper", "lower", "$color", 0.06),)

    class Params(BaseModel):
        length: int = _length(20)
        mult: float = Field(2.0, gt=0, le=20, title="Deviations", json_schema_extra={"step": 0.5})
        source: SOURCES = "close"
        color: str = _color("#4f8cff")

    @staticmethod
    def warmup(p):
        return p.length

    @staticmethod
    def compute(bars, p):
        x = source(bars, p.source)
        basis, width = sma(x, p.length), p.mult * stdev(x, p.length)
        return {"basis": basis, "upper": basis + width, "lower": basis - width}


@register
class Donchian(Indicator):
    id, title, short, overlay = "donchian", "Donchian Channels", "DC", True
    plots = (Plot("upper", "Upper", "$color"), Plot("lower", "Lower", "$color"),
             Plot("mid", "Middle", "$color", style="dashed"))
    fills = (Fill("upper", "lower", "$color", 0.05),)

    class Params(BaseModel):
        length: int = _length(20)
        color: str = _color("#26a69a")

    @staticmethod
    def warmup(p):
        return p.length

    @staticmethod
    def compute(bars, p):
        upper, lower = highest(bars.high, p.length), lowest(bars.low, p.length)
        return {"upper": upper, "lower": lower, "mid": (upper + lower) / 2}


@register
class RSI(Indicator):
    id, title, short = "rsi", "Relative Strength Index", "RSI"
    plots = (Plot("rsi", "RSI", "$color", width=2),)
    levels = (Level(70, "Overbought"), Level(30, "Oversold"))

    class Params(BaseModel):
        length: int = _length(14)
        source: SOURCES = "close"
        color: str = _color("#a78bfa")

    @staticmethod
    def warmup(p):
        return 25 * p.length

    @staticmethod
    def compute(bars, p):
        x = source(bars, p.source)
        change = np.r_[np.nan, np.diff(x)] if len(x) else np.empty(0)
        up, down = rma(np.maximum(change, 0), p.length), rma(np.maximum(-change, 0), p.length)
        total = up + down
        flat = total == 0                                       # no movement at all: neutral
        return {"rsi": np.where(flat, 50.0, 100 * up / np.where(flat, 1.0, total))}


@register
class MACD(Indicator):
    id, title, short = "macd", "MACD", "MACD"
    plots = (Plot("hist", "Histogram", "#26a69a", kind="columns", down_color="#ef5350"),
             Plot("macd", "MACD", "#4f8cff", width=2), Plot("signal", "Signal", "#f0b429", width=2))

    class Params(BaseModel):
        fast: int = _length(12, "Fast length")
        slow: int = _length(26, "Slow length")
        signal: int = _length(9, "Signal length")
        source: SOURCES = "close"

    @staticmethod
    def warmup(p):
        return 12 * (max(p.fast, p.slow) + p.signal)

    @staticmethod
    def compute(bars, p):
        x = source(bars, p.source)
        line = ema(x, p.fast) - ema(x, p.slow)
        signal = ema(line, p.signal)
        return {"macd": line, "signal": signal, "hist": line - signal}


@register
class ATR(Indicator):
    id, title, short = "atr", "Average True Range", "ATR"
    plots = (Plot("atr", "ATR", "$color", width=2),)

    class Params(BaseModel):
        length: int = _length(14)
        color: str = _color("#ef5350")

    @staticmethod
    def warmup(p):
        return 25 * p.length

    @staticmethod
    def compute(bars, p):
        return {"atr": rma(true_range(bars), p.length)}


@register
class Stochastic(Indicator):
    id, title, short = "stoch", "Stochastic", "Stoch"
    plots = (Plot("k", "%K", "#4f8cff", width=2), Plot("d", "%D", "#f0b429"))
    levels = (Level(80, "Overbought"), Level(20, "Oversold"))

    class Params(BaseModel):
        length: int = _length(14, "%K length")
        smooth: int = _length(3, "%K smoothing")
        d: int = _length(3, "%D length")

    @staticmethod
    def warmup(p):
        return p.length + p.smooth + p.d

    @staticmethod
    def compute(bars, p):
        low = lowest(bars.low, p.length)
        span = highest(bars.high, p.length) - low
        raw = np.where(span == 0, 50.0, 100 * (bars.close - low) / np.where(span == 0, 1.0, span))
        k = sma(raw, p.smooth)
        return {"k": k, "d": sma(k, p.d)}
