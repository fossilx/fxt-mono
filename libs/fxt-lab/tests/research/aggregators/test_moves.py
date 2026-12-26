"""Buy-side move scan (fxtlab.research.aggregators.moves)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.research.aggregators import (
    buy_moves,
    fx_week_opens,
    grid_starts,
    grid_windows,
    lake_buy_moves,
    lake_grid_windows,
    pip_size,
)
from fxtlab.research.aggregators import moves as moves_mod

TICK_SCHEMA = {
    "dtime": pl.Datetime("ms", "UTC"),
    "bidPrice": pl.Float64,
    "askPrice": pl.Float64,
    "bidVolume": pl.Float64,
    "askVolume": pl.Float64,
}
WK = datetime(2024, 3, 10, 21, tzinfo=UTC)                        # an EDT week open
PIP = 0.01


def _ticks(times: list[datetime], bids: list[float]) -> pl.DataFrame:
    n = len(times)
    return pl.DataFrame({"dtime": times, "bidPrice": bids, "askPrice": bids,
                         "bidVolume": [1.0] * n, "askVolume": [1.0] * n}, schema=TICK_SCHEMA)


def _random_ticks(start: datetime, end: datetime, n: int, seed: int = 0, step: float = 0.02) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    offs = np.sort(rng.integers(0, int((end - start).total_seconds() * 1000), n))
    bids = (150 + np.cumsum(rng.normal(0, step, n))).tolist()
    return _ticks([start + timedelta(milliseconds=int(o)) for o in offs], bids)


def _reference(windows: pl.DataFrame, ticks: pl.DataFrame, n_pips: float, pip: float, r_pips: float) -> list[tuple]:
    """ Slow, obvious version: (start_time, cross_time, end_time, peak_price, tick_count). """
    t = ticks["dtime"].to_list()
    p = ((ticks["bidPrice"] + ticks["askPrice"]) / 2).to_list()
    cand = windows.filter((pl.col("close") - pl.col("open")) / pip > n_pips).sort("t_start")
    out, resume = [], None
    for ws, op in cand.select("t_start", "open").iter_rows():
        if resume is not None and ws < resume:
            continue
        level = op + n_pips * pip
        k = next(i for i in range(len(t)) if t[i] > ws and p[i] >= level)
        cross, peak, count = t[k], p[k], 0
        while k < len(t) and p[k] >= max(peak, p[k]) - r_pips * pip:
            peak, count, k = max(peak, p[k]), count + 1, k + 1
        if k == len(t):
            out.append((ws, cross, None, peak, count))
            break
        out.append((ws, cross, t[k], peak, count))
        resume = t[k]
    return out


#! ---- hand-made paths -----------------------------------------------------------
def _hour_windows(ticks: pl.DataFrame, n: int = 6) -> pl.DataFrame:
    return grid_windows(ticks, grid_starts([WK], timedelta(hours=1), timedelta(hours=1)).head(n), price="bid")


def test_one_move_start_to_end():
    m = lambda x: WK + timedelta(minutes=x)  # noqa: E731
    ticks = _ticks(
        [WK - timedelta(days=2), m(10), m(20), m(30), m(50), m(70), m(80), m(100)],
        [100.00, 100.05, 100.25, 100.40, 100.30, 100.19, 100.50, 100.10],
    )
    w = _hour_windows(ticks)
    got = buy_moves(w, ticks, n_pips=20, pip=PIP, price="bid")
    assert got.height == 1
    r = got.row(0, named=True)
    assert r["start_time"] == WK and r["start_price"] == 100.00
    assert r["level"] == pytest.approx(100.20)
    assert (r["cross_time"], r["cross_price"]) == (m(20), 100.25)
    assert (r["end_time"], r["end_price"]) == (m(70), 100.19)
    assert (r["peak_time"], r["peak_price"]) == (m(30), 100.40)
    assert r["peak_pips"] == pytest.approx(40)
    assert r["tick_count"] == 3 and r["status"] == "ended"
    # the 01:00 window starts before the move's end (01:10), so it's never a candidate


def test_scan_resumes_after_the_end():
    m = lambda x: WK + timedelta(minutes=x)  # noqa: E731
    ticks = _ticks(
        [WK - timedelta(days=2), m(30), m(70), m(130), m(150), m(170), m(190)],
        [100.00, 100.30, 100.05, 100.05, 100.30, 100.60, 100.45],
    )
    got = buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, price="bid")
    assert got["start_time"].to_list() == [WK, WK + timedelta(hours=2)]
    assert got["status"].to_list() == ["ended", "open"]          # the second never pulls back 20 pips from 100.60
    assert got["end_time"][1] is None


def test_max_duration_times_out_and_resumes():
    m = lambda x: WK + timedelta(minutes=x)  # noqa: E731
    ticks = _ticks(
        [WK - timedelta(days=2), m(30), m(100), m(200), m(250), m(290), m(310)],
        [100.00, 100.30, 100.35, 100.40, 100.70, 100.65, 100.10],
    )
    got = buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, price="bid",
                    max_duration=timedelta(hours=2))
    assert got["status"].to_list() == ["timeout", "ended"]
    assert got["start_time"].to_list() == [WK, WK + timedelta(hours=4)]
    assert got["tick_count"][0] == 2                              # ticks at 00:30 and 01:40, not 03:20


def test_dip_below_level_does_not_end_the_move():
    m = lambda x: WK + timedelta(minutes=x)  # noqa: E731
    ticks = _ticks(
        [WK - timedelta(days=2), m(20), m(30), m(40), m(50), m(90), m(100)],
        [100.00, 100.25, 100.15, 100.50, 100.60, 100.45, 100.35],
    )
    r = buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, price="bid").row(0, named=True)
    assert r["r_pips"] == 20
    assert (r["end_time"], r["end_price"]) == (m(100), 100.35)    # 25 pips under the 100.60 peak
    assert (r["peak_time"], r["peak_price"]) == (m(50), 100.60)
    assert r["tick_count"] == 5 and r["peak_pips"] == pytest.approx(60)
    # a tighter pullback ends it at the first 5-pip dip
    r = buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, r_pips=5, price="bid").row(0, named=True)
    assert r["end_time"] == m(30) and r["r_pips"] == 5


def test_no_moves():
    ticks = _ticks([WK - timedelta(days=2), WK + timedelta(minutes=30)], [100.0, 100.05])
    got = buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP)
    assert got.is_empty() and "peak_pips" in got.columns
    with pytest.raises(ValueError):
        buy_moves(_hour_windows(ticks), ticks, n_pips=0, pip=PIP)
    with pytest.raises(ValueError):
        buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, r_pips=-1)


def test_pip_size():
    assert (pip_size("EURJPY"), pip_size("eurusd")) == (0.01, 0.0001)


#! ---- against the slow version --------------------------------------------------
@pytest.mark.parametrize(("n_pips", "r_pips"), [(5, None), (15, None), (40, None), (15, 5), (10, 30)])
def test_matches_reference(n_pips, r_pips, monkeypatch):
    monkeypatch.setattr(moves_mod, "_FIRST_CHUNK", 7)               # force many small chunks
    monkeypatch.setattr(moves_mod, "_MAX_CHUNK", 50)
    start, end = datetime(2024, 3, 1, tzinfo=UTC), datetime(2024, 3, 23, tzinfo=UTC)
    ticks = _random_ticks(start, end, 6_000, seed=n_pips)
    windows = grid_windows(ticks, grid_starts(fx_week_opens(date(2024, 3, 1), date(2024, 3, 20)),
                                              timedelta(hours=4), timedelta(hours=1)))
    got = buy_moves(windows, ticks, n_pips=n_pips, pip=PIP, r_pips=r_pips)
    want = _reference(windows, ticks, n_pips, PIP, n_pips if r_pips is None else r_pips)
    assert len(want) > 0
    assert got.select("start_time", "cross_time", "end_time", "peak_price", "tick_count").rows() == want


#! ---- from a lake, across a year end ------------------------------------------------
def test_lake_buy_moves_cross_years(tmp_path):
    from fxtlake.paths import Lake

    lake = Lake(root=tmp_path)
    ticks = _random_ticks(datetime(2023, 12, 18, tzinfo=UTC), datetime(2024, 1, 13, tzinfo=UTC), 8_000, seed=5)
    for year, part in ticks.group_by(pl.col("dtime").dt.year()):
        d = tmp_path / f"raw/source=dukascopy/market=forex/symbol=EURJPY/interval=TICK/year={year[0]}"
        d.mkdir(parents=True)
        part.write_parquet(d / f"EURJPY-{year[0]}.parquet")

    windows = lake_grid_windows(lake, "EURJPY", duration=timedelta(hours=4), dt=timedelta(hours=1))
    got = lake_buy_moves(lake, "EURJPY", windows, n_pips=15)
    want = buy_moves(windows, ticks, n_pips=15, pip=0.01)
    assert set(got["symbol"]) == {"EURJPY"}
    assert got.drop("symbol").equals(want)
    assert (got["start_time"].dt.year() == 2023).any() and (got["start_time"].dt.year() == 2024).any()
