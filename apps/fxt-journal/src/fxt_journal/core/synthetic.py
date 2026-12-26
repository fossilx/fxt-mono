"""Deterministic synthetic forex bars (spec 30, M1 data source).

Design:
- The timeline is a sequence of forex sessions (17:00 -> 17:00 New York), Sunday..Thursday starts.
- Each session gets a daily log-return drawn from a generator seeded by (symbol, session index);
  session opens are the cumulative product from a fixed epoch, so any session can be
  generated independently once the (cheap) open/close table exists.
- Inside a session, 15-minute bars follow a Brownian bridge from the session open to its close,
  with an intraday volatility profile (busier in the London and New York sessions).
- After the Friday close the Sunday open is offset by a weekend gap (occasionally large).
- Coarser intervals are aggregated from the 15-minute bars (1H/4H UTC-aligned, 1D per session).
"""

from __future__ import annotations

import hashlib
import math
import random
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

import polars as pl

from .data import BAR_SCHEMA, Interval
from .periods import NEW_YORK, fx_session_start, ny_at

EPOCH_SUNDAY = date(1999, 12, 26)          # a Sunday; sessions are counted from here
BARS_PER_SESSION_NOMINAL = 96              # 15-minute bars in a 24h session
START_PRICES = {
    "EURUSD": 1.08, "GBPUSD": 1.27, "USDJPY": 150.0, "USDCHF": 0.88, "AUDUSD": 0.66,
    "USDCAD": 1.36, "NZDUSD": 0.61, "EURGBP": 0.85, "EURJPY": 162.0, "GBPJPY": 190.0,
    "XAUUSD": 2000.0,
}


def _seed(*parts: object) -> int:
    h = hashlib.blake2b("|".join(map(str, parts)).encode(), digest_size=8)
    return int.from_bytes(h.digest(), "big")


def _session_starts_between(start: datetime, end: datetime) -> list[tuple[int, datetime]]:
    """(index, start_utc) of sessions overlapping [start, end)."""
    first = fx_session_start(start)
    out: list[tuple[int, datetime]] = []
    d = first.astimezone(NEW_YORK).date()      # walk New York calendar days; sessions start Sun..Thu
    while True:
        s = ny_at(d)
        if s >= end:
            break
        if d.weekday() in (6, 0, 1, 2, 3):
            out.append((_session_index(d), s))
        d += timedelta(days=1)
    return out


def _session_index(ny_date: date) -> int:
    """Sequential index of the session starting on New York date ``ny_date`` (Sun..Thu)."""
    days = (ny_date - EPOCH_SUNDAY).days
    weeks, rem = divmod(days, 7)       # rem: 0=Sun .. 4=Thu
    if rem > 4:
        raise ValueError(f"no session starts on {ny_date} ({ny_date.strftime('%A')})")
    return weeks * 5 + rem


class SyntheticSource:
    def __init__(self, daily_vol: float = 0.006):
        self.daily_vol = daily_vol

    # ----------------------------------------------------------- session open/close table

    @lru_cache(maxsize=32)
    def _table(self, symbol: str, upto_index: int) -> tuple[tuple[float, float], ...]:
        """(open, close) for sessions 0..upto_index (inclusive)."""
        name = symbol.upper().split("#")[0]
        # "<series>:<symbol>" names a custom series such as a currency index (spec 21): start at 100
        base = price = 100.0 if ":" in name else START_PRICES.get(name, 1.0)
        regime_rng_cache: dict[int, tuple[float, float]] = {}
        rows: list[tuple[float, float]] = []
        for i in range(upto_index + 1):
            regime = i // 40                         # ~8 weeks per regime
            if regime not in regime_rng_cache:
                rr = random.Random(_seed(symbol, "regime", regime))
                vol_mult = rr.choice((0.6, 0.8, 1.0, 1.0, 1.2, 1.5))
                drift = rr.gauss(0.0, 0.00025)
                regime_rng_cache[regime] = (vol_mult, drift)
            vol_mult, drift = regime_rng_cache[regime]
            rng = random.Random(_seed(symbol, "session", i))
            if i > 0 and i % 5 == 0:                 # Sunday open after a weekend
                gap = rng.gauss(0.0, 0.0015)
                if rng.random() < 0.08:
                    gap += rng.choice((-1, 1)) * rng.uniform(0.004, 0.012)
                price *= math.exp(gap)
            pull = -0.004 * math.log(price / base)       # mean reversion keeps prices realistic
            ret = drift + pull + rng.gauss(0.0, self.daily_vol * vol_mult)
            open_ = price
            price = price * math.exp(ret)
            rows.append((open_, price))
        return tuple(rows)

    def _open_close(self, symbol: str, index: int) -> tuple[float, float]:
        upto = (index // 500 + 1) * 500           # grow in chunks so the cache is reused
        return self._table(symbol.upper(), upto)[index]

    # ----------------------------------------------------------- intraday

    @staticmethod
    def _intraday_weight(t: datetime) -> float:
        h = t.hour + t.minute / 60
        w = 0.45
        if 7 <= h < 16:
            w += 0.55                                 # London
        if 12 <= h < 21:
            w += 0.65                                 # New York
        if 21 <= h or h < 1:
            w *= 0.6                                  # rollover lull
        return w

    @lru_cache(maxsize=4096)
    def _session_bars(self, symbol: str, index: int, start: datetime) -> tuple[tuple, ...]:
        local_start = start.astimezone(NEW_YORK).date()
        end = ny_at(local_start + timedelta(days=1))
        n = int((end - start).total_seconds() // 900)        # 92/96/100 with DST shifts
        open_, close = self._open_close(symbol, index)
        rng = random.Random(_seed(symbol, "intraday", index))
        times = [start + timedelta(minutes=15 * k) for k in range(n + 1)]
        weights = [self._intraday_weight(times[k]) for k in range(n)]
        total_w = math.sqrt(sum(w * w for w in weights))
        scale = self.daily_vol / total_w
        x = [0.0]
        for w in weights:
            x.append(x[-1] + rng.gauss(0.0, w * scale))
        lo, lc = math.log(open_), math.log(close)
        path = [lo + (lc - lo) * k / n + (x[k] - x[n] * k / n) for k in range(n + 1)]
        bars = []
        for k in range(n):
            o, c = math.exp(path[k]), math.exp(path[k + 1])
            wick = abs(rng.gauss(0.0, weights[k] * scale * 0.6))
            h = max(o, c) * math.exp(wick * rng.random())
            l = min(o, c) * math.exp(-wick * rng.random())
            vol = 1000.0 * weights[k] * (1 + abs(path[k + 1] - path[k]) / (scale + 1e-12)) * rng.uniform(0.7, 1.3)
            bars.append((times[k], times[k + 1], o, h, l, c, vol))
        return tuple(bars)

    # ----------------------------------------------------------- public API

    def bars(self, symbol: str, interval: Interval, start: datetime, end: datetime,
             seed: int | None = None) -> pl.DataFrame:
        """`seed` selects an independent synthetic history for the symbol (None = the default one)."""
        if interval in (Interval.M1, Interval.M5):
            raise ValueError("synthetic data has no bars finer than 15M")
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        key = symbol.upper() if seed is None else f"{symbol.upper()}#{seed}"
        rows: list[tuple] = []
        for index, s in _session_starts_between(start, end):
            sb = self._session_bars(key, index, s)
            if interval is Interval.D1:
                rows.append((sb[0][0], sb[-1][1], sb[0][2], max(b[3] for b in sb),
                             min(b[4] for b in sb), sb[-1][5], sum(b[6] for b in sb)))
            else:
                rows.extend(sb)
        df = pl.DataFrame(rows, schema=list(BAR_SCHEMA), orient="row").cast(BAR_SCHEMA) if rows \
            else pl.DataFrame(schema=BAR_SCHEMA)
        if interval in (Interval.H1, Interval.H4) and df.height:
            every = "1h" if interval is Interval.H1 else "4h"
            df = (
                df.sort("time")
                .with_columns(pl.col("time").alias("bucket"))
                .group_by_dynamic("bucket", every=every, closed="left", label="left")
                .agg(
                    pl.col("time").first(),          # first real bar, e.g. the Sunday open
                    pl.col("end").max(),
                    pl.col("open").first(),
                    pl.col("high").max(),
                    pl.col("low").min(),
                    pl.col("close").last(),
                    pl.col("volume").sum(),
                )
                .select(list(BAR_SCHEMA))
            )
        return df.filter((pl.col("time") >= start) & (pl.col("time") < end))
