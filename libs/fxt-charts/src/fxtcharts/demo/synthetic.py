"""Made-up forex data: the same prices every time, on the real market calendar.

Good enough to look and move like a currency pair; not a model of one.
"""

from __future__ import annotations

import zlib
from datetime import datetime, timezone

import numpy as np

from ..core.bars import DAY, MINUTE, Bars, new_york_time
from ..core.source import Instrument

START = datetime(2024, 1, 1, tzinfo=timezone.utc)
END = datetime(2026, 1, 1, tzinfo=timezone.utc)

#         symbol     description                          start    digits  yearly volatility
PAIRS = [("EURUSD", "Euro / US Dollar",                   1.0950,  5, 0.075),
         ("GBPUSD", "British Pound / US Dollar",          1.2700,  5, 0.085),
         ("USDJPY", "US Dollar / Japanese Yen",           143.500, 3, 0.100),
         ("USDCHF", "US Dollar / Swiss Franc",            0.8500,  5, 0.080),
         ("AUDUSD", "Australian Dollar / US Dollar",      0.6750,  5, 0.100),
         ("USDCAD", "US Dollar / Canadian Dollar",        1.3350,  5, 0.065),
         ("NZDUSD", "New Zealand Dollar / US Dollar",     0.6250,  5, 0.100),
         ("EURJPY", "Euro / Japanese Yen",                157.000, 3, 0.095)]


def market_minutes(start: datetime = START, end: datetime = END) -> np.ndarray:
    """Every minute the forex market is open: Sunday 17:00 to Friday 17:00 New York."""
    t = np.arange(int(start.timestamp()), int(end.timestamp()), MINUTE, dtype=np.int64)
    shifted = new_york_time(t) + 7 * 3600                    # 17:00 New York becomes midnight
    return t[((shifted // DAY - 4) % 7) < 5]                 # Monday to Friday sessions


class SyntheticSource:
    name = "Synthetic data"
    resolution = 60

    def __init__(self) -> None:
        self._pairs = {p[0]: p for p in PAIRS}
        self._cache: dict[str, Bars] = {}
        self._time: np.ndarray | None = None

    def instruments(self) -> list[Instrument]:
        return [Instrument(symbol, description, digits) for symbol, description, _, digits, _ in PAIRS]

    def bars(self, symbol: str) -> Bars:
        if symbol not in self._cache:
            self._cache[symbol] = self._make(symbol)
        return self._cache[symbol]

    def _make(self, symbol: str) -> Bars:
        if symbol not in self._pairs:
            raise ValueError(f"unknown symbol '{symbol}'")
        _, _, start, digits, yearly = self._pairs[symbol]
        if self._time is None:
            self._time = market_minutes()
        time, n = self._time, len(self._time)
        rng = np.random.default_rng(zlib.crc32(symbol.encode()))

        # Busier during London and New York hours; quiet and wild stretches lasting days.
        hour = (time % DAY) / 3600
        daily = 0.55 + 0.65 * np.exp(-((hour - 8.5) / 2.5) ** 2) + 0.9 * np.exp(-((hour - 14) / 2.5) ** 2)
        knots = np.arange(0, n + 720, 720)
        mood = np.cumsum(rng.normal(0, 0.12, len(knots)))
        mood -= np.linspace(mood[0], mood[-1], len(mood))
        vol = daily * np.exp(np.clip(np.interp(np.arange(n), knots, mood), -0.7, 0.9))
        vol *= yearly / np.sqrt(260 * 1440) / np.sqrt(np.mean(vol ** 2))

        # Slow trends that come and go, on top of fat-tailed noise.
        trend = np.interp(np.arange(n), knots, rng.normal(0, 0.035, len(knots)))
        noise = rng.standard_t(5, n) / np.sqrt(5 / 3)
        close = start * np.exp(np.cumsum(vol * (noise + trend)))
        open_ = np.r_[start, close[:-1]]
        reach = np.abs(rng.normal(0, 0.55, (2, n))) * vol * close
        high = np.maximum(open_, close) + reach[0]
        low = np.minimum(open_, close) - reach[1]
        volume = np.round(60 * daily * rng.gamma(3, 1 / 3, n)) + 1
        return Bars(time, *(np.round(a, digits) for a in (open_, high, low, close)), volume)
