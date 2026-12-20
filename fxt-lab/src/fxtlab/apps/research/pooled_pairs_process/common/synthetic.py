"""Synthetic FX-like bars on the Sun 22:00 -> Fri 22:00 UTC week, for testing only."""
from datetime import datetime, timedelta, timezone

import numpy as np
import polars as pl


def fx_bars(weeks: int = 4, seed: int = 7, start_price: float = 160.0):
    rng = np.random.default_rng(seed)
    start = datetime(2024, 3, 3, 22, tzinfo=timezone.utc)  # a Sunday
    t = pl.datetime_range(start, start + timedelta(weeks=weeks), "1m", eager=True, time_zone="UTC")
    wd, hr = t.dt.weekday(), t.dt.hour()
    t = t.filter(~(((wd == 5) & (hr >= 22)) | (wd == 6) | ((wd == 7) & (hr < 22))))

    close = start_price * np.exp(np.cumsum(rng.standard_t(4, len(t)) * 0.00012))
    wick = np.abs(rng.normal(0, 0.00005, len(t))) * start_price
    m1 = pl.DataFrame({"time": t, "mid_close": close}).with_columns(
        pl.col("mid_close").shift(1).fill_null(close[0]).alias("mid_open")
    ).with_columns(
        (pl.max_horizontal("mid_open", "mid_close") + wick).alias("mid_high"),
        (pl.min_horizontal("mid_open", "mid_close") - wick).alias("mid_low"),
    ).select("time", "mid_open", "mid_high", "mid_low", "mid_close")

    h1 = m1.group_by_dynamic("time", every="1h").agg(
        pl.col("mid_open").first(), pl.col("mid_high").max(), pl.col("mid_low").min(), pl.col("mid_close").last()
    )
    return m1, h1