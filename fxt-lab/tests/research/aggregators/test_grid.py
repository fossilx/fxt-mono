"""Grid windows (fxtlab.research.aggregators.grid)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from polars.testing import assert_series_equal

from fxtlab.research.aggregators.grid import (
    WEEK_LENGTH,
    fx_week_opens,
    grid_starts,
    grid_windows,
    lake_grid_windows,
)

TICK_SCHEMA = {
    "dtime": pl.Datetime("ms", "UTC"),
    "bidPrice": pl.Float64,
    "askPrice": pl.Float64,
    "bidVolume": pl.Float64,
    "askVolume": pl.Float64,
}


def _ticks(times: list[datetime], bids: list[float], spread: float = 0.02) -> pl.DataFrame:
    n = len(times)
    return pl.DataFrame({
        "dtime": times,
        "bidPrice": bids,
        "askPrice": [b + spread for b in bids],
        "bidVolume": [1.0] * n,
        "askVolume": [1.0] * n,
    }, schema=TICK_SCHEMA)


def _random_ticks(start: datetime, end: datetime, n: int, seed: int = 0) -> pl.DataFrame:
    """ Random ticks over [start, end), weekends included (the grid must ignore them). """
    rng = np.random.default_rng(seed)
    span_ms = int((end - start).total_seconds() * 1000)
    offs = np.sort(rng.integers(0, span_ms, n))
    offs[::50] = (offs[::50] // 3_600_000) * 3_600_000          # some ticks exactly on the hour
    offs = np.sort(offs)
    times = [start + timedelta(milliseconds=int(o)) for o in offs]
    bids = (150 + np.cumsum(rng.normal(0, 0.01, n))).tolist()
    return _ticks(times, bids)


def _brute(ticks: pl.DataFrame, windows: pl.DataFrame) -> list[dict]:
    t = ticks.with_columns(((pl.col("bidPrice") + pl.col("askPrice")) / 2).alias("p"))
    rows = []
    for ws, we in windows.select("t_start", "t_end").iter_rows():
        inside = t.filter((pl.col("dtime") > ws) & (pl.col("dtime") <= we))
        before_s = t.filter(pl.col("dtime") <= ws)
        before_e = t.filter(pl.col("dtime") <= we)
        rows.append({
            "tick_count": inside.height,
            "high": inside["p"].max() if inside.height else None,
            "low": inside["p"].min() if inside.height else None,
            "open": before_s["p"][-1] if before_s.height else None,
            "close": before_e["p"][-1] if before_e.height else None,
        })
    return rows


#! ---- the trading week ---------------------------------------------------------
def test_week_opens_follow_new_york_dst():
    opens = fx_week_opens(date(2024, 3, 1), date(2024, 3, 20))
    # EST until Sun 10 Mar 2024, then EDT
    assert opens.to_list() == [
        datetime(2024, 3, 3, 22, tzinfo=UTC),
        datetime(2024, 3, 10, 21, tzinfo=UTC),
        datetime(2024, 3, 17, 21, tzinfo=UTC),
    ]


def test_grid_stays_inside_the_week():
    opens = fx_week_opens(date(2024, 3, 1), date(2024, 3, 20))
    g = grid_starts(opens, duration=timedelta(hours=8), dt=timedelta(hours=3))
    assert (g["t_end"] - g["t_start"] == timedelta(hours=8)).all()
    assert (g["t_start"] >= g["week_open"]).all()
    assert (g["t_end"] <= g["week_open"] + WEEK_LENGTH).all()
    per_week = g.group_by("week_open").len()["len"]
    assert (per_week == (120 - 8) // 3 + 1).all()                 # 38 windows per week
    first = g.filter(pl.col("week_open") == opens[0])
    assert first["t_start"][1] - first["t_start"][0] == timedelta(hours=3)


def test_whole_week_window():
    g = grid_starts(fx_week_opens(date(2024, 3, 1), date(2024, 3, 7)), WEEK_LENGTH, timedelta(hours=1))
    assert g.height == 1


@pytest.mark.parametrize(("duration", "dt"), [
    (timedelta(days=6), timedelta(hours=1)),
    (timedelta(hours=1), timedelta(0)),
    (timedelta(0), timedelta(hours=1)),
])
def test_bad_spacing(duration, dt):
    with pytest.raises(ValueError):
        grid_starts(fx_week_opens(date(2024, 3, 1), date(2024, 3, 7)), duration, dt)


#! ---- window stats ---------------------------------------------------------------
def test_matches_brute_force_across_dst_and_weekends():
    start, end = datetime(2024, 3, 1, tzinfo=UTC), datetime(2024, 3, 23, tzinfo=UTC)
    ticks = _random_ticks(start, end, 40_000)
    windows = grid_starts(fx_week_opens(date(2024, 3, 1), date(2024, 3, 20)),
                          duration=timedelta(hours=5), dt=timedelta(minutes=90))
    got = grid_windows(ticks, windows)
    want = _brute(ticks, windows)
    assert got.height == len(want)
    want = pl.DataFrame(want, schema_overrides={"tick_count": pl.UInt32})
    for key in ("tick_count", "high", "low", "open", "close"):
        assert_series_equal(got[key], want[key], check_exact=False)


def test_boundaries_are_start_exclusive_end_inclusive():
    wk = datetime(2024, 3, 10, 21, tzinfo=UTC)                    # an EDT week open
    windows = grid_starts([wk], duration=timedelta(hours=1), dt=timedelta(hours=1)).head(2)
    ticks = _ticks(
        [wk - timedelta(days=2), wk, wk + timedelta(minutes=30), wk + timedelta(hours=1)],
        [100.0, 101.0, 103.0, 102.0],
    )
    w = grid_windows(ticks, windows, price="bid").row(0, named=True)
    assert w["open"] == 101.0                                     # the tick at t_start is the opening quote...
    assert w["tick_count"] == 2                                   # ...but not inside the window
    assert (w["high"], w["low"], w["close"]) == (103.0, 102.0, 102.0)
    assert w["age_start"] == 0.0 and w["age_end"] == 0.0
    assert w["ret"] == pytest.approx(np.log(102 / 101))
    assert w["spread_start"] == pytest.approx(0.02)


def test_empty_window_and_no_prior_quote():
    wk = datetime(2024, 3, 10, 21, tzinfo=UTC)
    windows = grid_starts([wk], duration=timedelta(hours=1), dt=timedelta(hours=1)).head(3)
    ticks = _ticks([wk + timedelta(minutes=90)], [100.0])
    w = grid_windows(ticks, windows)
    first, second, third = w.rows(named=True)
    assert first["tick_count"] == 0 and first["open"] is None and first["high"] is None
    assert first["ret"] is None and first["age_start"] is None
    assert second["tick_count"] == 1 and second["open"] is None and second["close"] == pytest.approx(100.01)
    assert third["tick_count"] == 0 and third["open"] == third["close"]
    assert third["high"] is None and third["age_end"] == pytest.approx(5400.0)


def test_price_choice_and_unsorted_input():
    wk = datetime(2024, 3, 10, 21, tzinfo=UTC)
    windows = grid_starts([wk], duration=timedelta(hours=1), dt=timedelta(hours=1)).head(1)
    ticks = _ticks([wk + timedelta(minutes=20), wk + timedelta(minutes=10)], [101.0, 100.0])
    ask = grid_windows(ticks, windows, price="ask").row(0, named=True)
    assert (ask["high"], ask["close"]) == (pytest.approx(101.02), pytest.approx(101.02))
    with pytest.raises(ValueError):
        grid_windows(ticks, windows, price="last")


#! ---- from a lake ---------------------------------------------------------------
def test_lake_grid_windows_crosses_the_year(tmp_path):
    from fxtlake.paths import Lake

    lake = Lake(root=tmp_path)
    start, end = datetime(2023, 12, 20, tzinfo=UTC), datetime(2024, 1, 13, tzinfo=UTC)
    ticks = _random_ticks(start, end, 20_000, seed=3)
    for year, part in ticks.group_by(pl.col("dtime").dt.year()):
        d = tmp_path / f"raw/source=dukascopy/market=forex/symbol=EURJPY/interval=TICK/year={year[0]}"
        d.mkdir(parents=True)
        part.write_parquet(d / f"EURJPY-{year[0]}.parquet")

    duration, dt = timedelta(hours=6), timedelta(hours=2)
    got = lake_grid_windows(lake, "EURJPY", duration=duration, dt=dt)
    assert set(got["symbol"]) == {"EURJPY"}
    assert got["week_open"].dt.year().unique().sort().to_list() == [2023, 2024]
    assert got["t_start"].is_sorted() and got["t_start"].n_unique() == got.height

    # the week opening Sun 31 Dec 2023 runs into 2024; it must match a single-frame computation
    windows = grid_starts(fx_week_opens(date(2023, 12, 17), date(2024, 1, 7)), duration, dt)
    want = grid_windows(ticks, windows)
    joined = got.join(want, on="t_start", suffix="_w")
    assert joined.height == want.height
    for key in ("tick_count", "high", "low", "open", "close"):
        assert_series_equal(joined[key], joined[f"{key}_w"], check_exact=False, check_names=False)
