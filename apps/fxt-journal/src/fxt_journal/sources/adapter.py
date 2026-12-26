"""SourceAdapter: any NativeSource as the BarSource that DataView wraps (spec 31).

- Intervals the source doesn't have are built from the coarsest native interval that divides them.
- Intraday buckets are UTC-aligned, labelled with their first real bar, and end at the bucket
  boundary or at the Friday 17:00 New York close if that comes first.
- Daily bars are forex sessions (17:00 -> 17:00 New York, DST-aware).
- Requests are widened to whole buckets, so a bucket still open at a visibility limit gets an
  `end` past the limit and DataView hides it whole (bar-close rule, spec 30).
- Native bars are cached in month chunks (LRU).
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone

import polars as pl

from ..core.data import BAR_SCHEMA, Interval
from ..core.periods import NEW_YORK, fx_session_start, ny_at
from .api import NativeSource, SourceError

_DAY = timedelta(days=1)
CACHE_CHUNKS = 64


def empty_bars() -> pl.DataFrame:
    return pl.DataFrame(schema=BAR_SCHEMA)


def base_interval(interval: Interval, native: frozenset[Interval]) -> Interval | None:
    """The native interval `interval` is built from (itself if native), or None if impossible."""
    if interval in native:
        return interval
    want = interval.nominal
    limit = timedelta(hours=1) if interval is Interval.D1 else want     # daily: sessions start at 17:00 NY
    options = [n for n in native if n is not Interval.D1 and n.nominal <= limit
               and (want % n.nominal) == timedelta(0)]
    return max(options, key=lambda n: n.nominal) if options else None


def friday_closes(start: datetime, end: datetime) -> list[datetime]:
    """Friday 17:00 New York closes (UTC) between start - 7 days and end + 7 days."""
    d = (start - 7 * _DAY).astimezone(NEW_YORK).date()
    d += timedelta(days=(4 - d.weekday()) % 7)
    out = []
    while True:
        c = ny_at(d)
        if c > end + 7 * _DAY:
            return out
        out.append(c)
        d += timedelta(days=7)


def _floor(t: datetime, step: timedelta) -> datetime:
    secs = int(step.total_seconds())
    e = int(t.timestamp())
    return datetime.fromtimestamp(e - e % secs, timezone.utc)


def _ceil(t: datetime, step: timedelta) -> datetime:
    f = _floor(t, step)
    return f if f == t else f + step


def _months(start: datetime, end: datetime) -> list[tuple[int, int]]:
    y, m = start.year, start.month
    out = []
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _month_range(y: int, m: int) -> tuple[datetime, datetime]:
    a = datetime(y, m, 1, tzinfo=timezone.utc)
    b = datetime(y + 1, 1, 1, tzinfo=timezone.utc) if m == 12 else datetime(y, m + 1, 1, tzinfo=timezone.utc)
    return a, b


def normalize(df: pl.DataFrame, interval: Interval) -> pl.DataFrame:
    """BAR_SCHEMA columns in order, `end` filled as time + interval where missing, sorted by time."""
    if "end" not in df.columns:
        df = df.with_columns(pl.lit(None, dtype=BAR_SCHEMA["end"]).alias("end"))
    if "volume" not in df.columns:
        df = df.with_columns(pl.lit(0.0).alias("volume"))
    df = df.select(list(BAR_SCHEMA)).cast(BAR_SCHEMA)
    df = df.with_columns(pl.coalesce("end", pl.col("time") + pl.duration(seconds=int(interval.nominal.total_seconds()))))
    return df.sort("time")


def aggregate(df: pl.DataFrame, interval: Interval, start: datetime, end: datetime) -> pl.DataFrame:
    """Build `interval` bars from finer native bars (see module doc)."""
    if df.height == 0:
        return empty_bars()
    df = df.sort("time")
    if interval is Interval.D1:
        local = pl.col("time").dt.convert_time_zone(NEW_YORK.key).dt.replace_time_zone(None)
        sdate = (local - pl.duration(hours=17)).dt.date()
        # Saturday-dated bars (Sunday before 17:00) belong to the Sunday session
        sdate = pl.when(sdate.dt.weekday() == 6).then(sdate + pl.duration(days=1)).otherwise(sdate)
        g = (df.with_columns(sdate.alias("_k"))
             .group_by("_k", maintain_order=True)
             .agg(pl.col("open").first(), pl.col("high").max(), pl.col("low").min(),
                  pl.col("close").last(), pl.col("volume").sum()))
        keys: list[date] = g["_k"].to_list()
        times = [ny_at(k) for k in keys]
        ends = [ny_at(k + _DAY) for k in keys]
        out = g.with_columns(pl.Series("time", times, dtype=BAR_SCHEMA["time"]),
                             pl.Series("end", ends, dtype=BAR_SCHEMA["end"])).select(list(BAR_SCHEMA))
    else:
        step = interval.nominal
        every = f"{int(step.total_seconds())}s"
        g = (df.with_columns(pl.col("time").dt.truncate(every).alias("_b"))
             .group_by("_b", maintain_order=True)
             .agg(pl.col("time").first(), pl.col("open").first(), pl.col("high").max(),
                  pl.col("low").min(), pl.col("close").last(), pl.col("volume").sum()))
        closes = friday_closes(start, end)
        ends = []
        for b in g["_b"].to_list():
            e = b + step
            for c in closes:
                if b < c < e:
                    e = c
                    break
            ends.append(e)
        out = g.with_columns(pl.Series("end", ends, dtype=BAR_SCHEMA["end"])).select(list(BAR_SCHEMA))
    return out.cast(BAR_SCHEMA).sort("time")


class SourceAdapter:
    """BarSource over a NativeSource: resampling, Friday-close bucket ends, month-chunk cache."""

    def __init__(self, native: NativeSource, cacheable: bool = True, name: str = ""):
        self.native_source = native
        self.cacheable = cacheable
        self.name = name
        self._cache: OrderedDict[tuple, pl.DataFrame] = OrderedDict()
        self._lock = threading.Lock()

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def _native(self, symbol: str, interval: Interval, start: datetime, end: datetime,
                seed: int | None) -> pl.DataFrame:
        if not self.cacheable:
            return normalize(self._fetch(symbol, interval, start, end, seed), interval)
        parts = []
        for y, m in _months(start, end - timedelta(microseconds=1)):
            key = (symbol, interval, seed, y, m)
            with self._lock:
                df = self._cache.get(key)
                if df is not None:
                    self._cache.move_to_end(key)
            if df is None:
                a, b = _month_range(y, m)
                df = normalize(self._fetch(symbol, interval, a, b, seed), interval)
                with self._lock:
                    self._cache[key] = df
                    while len(self._cache) > CACHE_CHUNKS:
                        self._cache.popitem(last=False)
            parts.append(df)
        df = pl.concat(parts) if parts else empty_bars()
        return df.filter((pl.col("time") >= start) & (pl.col("time") < end))

    def _fetch(self, symbol, interval, start, end, seed) -> pl.DataFrame:
        try:
            return self.native_source.bars(symbol, interval, start, end, seed=seed)
        except SourceError:
            raise
        except Exception as exc:                       # a source bug or driver error, readable
            raise SourceError(f"{self.name or 'data source'}: {type(exc).__name__}: {exc}") from exc

    def bars(self, symbol: str, interval: Interval, start: datetime, end: datetime,
             seed: int | None = None) -> pl.DataFrame:
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        if end <= start:
            return empty_bars()
        native = frozenset(self.native_source.native)
        base = base_interval(interval, native)
        if base is None:
            have = ", ".join(sorted(i.value for i in native)) or "none"
            raise SourceError(f"{self.name or 'this source'} can't provide {interval.value} bars (it has {have})")
        if base is interval:
            return self._native(symbol, interval, start, end, seed)
        if interval is Interval.D1:
            fstart = fx_session_start(start)
            s_end = fx_session_start(end)
            fend = s_end if s_end == end else s_end + _DAY + timedelta(hours=2)   # DST-safe next roll
        else:
            fstart, fend = _floor(start, interval.nominal), _ceil(end, interval.nominal)
        df = aggregate(self._native(symbol, base, fstart, fend, seed), interval, fstart, fend)
        return df.filter((pl.col("time") >= start) & (pl.col("time") < end))
