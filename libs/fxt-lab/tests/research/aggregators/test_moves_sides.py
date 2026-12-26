"""Sell side, troughs, column thresholds and labels (fxtlab.research.aggregators.moves / grid)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.research import plots
from fxtlab.research.aggregators import (
    add_range_threshold,
    buy_moves,
    fx_week_opens,
    grid_starts,
    grid_windows,
    label_windows,
    lake_grid_windows,
    lake_moves,
    scan_moves,
    sell_moves,
)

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


def _random_ticks(start: datetime, end: datetime, n: int, seed: int = 0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    offs = np.sort(rng.integers(0, int((end - start).total_seconds() * 1000), n))
    steps = rng.integers(-3, 4, n) * 0.005                         # prices on a 0.005 grid: exact mirrors
    return _ticks([start + timedelta(milliseconds=int(o)) for o in offs], (150 + np.cumsum(steps)).tolist())


def _hour_windows(ticks: pl.DataFrame, n: int = 6) -> pl.DataFrame:
    return grid_windows(ticks, grid_starts([WK], timedelta(hours=1), timedelta(hours=1)).head(n), price="bid")


def _mirror(ticks: pl.DataFrame, c: float = 300.0) -> pl.DataFrame:
    return ticks.with_columns((c - pl.col("bidPrice")).alias("bidPrice"), (c - pl.col("askPrice")).alias("askPrice"))


m = lambda x: WK + timedelta(minutes=x)  # noqa: E731


#! ---- troughs -------------------------------------------------------------------
def test_trough_is_the_low_before_the_crossing():
    ticks = _ticks(
        [WK - timedelta(days=2), m(10), m(20), m(30), m(40), m(50), m(70)],
        [100.00, 99.95, 99.90, 100.05, 100.25, 100.40, 100.15],
    )
    r = buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, price="bid").row(0, named=True)
    assert (r["trough_time"], r["trough_price"]) == (m(20), 99.90)
    assert r["cross_time"] == m(40)
    assert r["peak_pips"] == pytest.approx(40) and r["move_pips"] == pytest.approx(50)
    assert r["side"] == "buy" and r["n_pips"] == 20


def test_trough_defaults_to_the_start():
    ticks = _ticks([WK - timedelta(days=2), m(10), m(20), m(70)], [100.00, 100.10, 100.30, 100.05])
    r = buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, price="bid").row(0, named=True)
    assert (r["trough_time"], r["trough_price"]) == (WK, 100.00)
    assert r["move_pips"] == pytest.approx(r["peak_pips"])


#! ---- sell side -----------------------------------------------------------------
def test_one_sell_move():
    ticks = _ticks(
        [WK - timedelta(days=2), m(10), m(20), m(30), m(50), m(70)],
        [100.00, 100.05, 99.75, 99.60, 99.70, 99.81],
    )
    got = sell_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, price="bid")
    assert got.height == 1
    r = got.row(0, named=True)
    assert r["side"] == "sell" and r["level"] == pytest.approx(99.80)
    assert (r["trough_time"], r["trough_price"]) == (m(10), 100.05)   # the high before the drop
    assert (r["cross_time"], r["peak_price"], r["end_time"]) == (m(20), 99.60, m(70))
    assert r["peak_pips"] == pytest.approx(40) and r["move_pips"] == pytest.approx(45)
    assert buy_moves(_hour_windows(ticks), ticks, n_pips=20, pip=PIP, price="bid").is_empty()


def test_sell_is_buy_on_the_mirrored_price():
    start, end = datetime(2024, 3, 1, tzinfo=UTC), datetime(2024, 3, 23, tzinfo=UTC)
    ticks = _random_ticks(start, end, 6_000, seed=3)
    weeks = grid_starts(fx_week_opens(date(2024, 3, 1), date(2024, 3, 20)), timedelta(hours=4), timedelta(hours=1))
    kw = {"n_pips": 15, "pip": PIP, "r_pips": 10}
    buys = buy_moves(grid_windows(ticks, weeks), ticks, **kw)
    sells = sell_moves(grid_windows(_mirror(ticks), weeks), _mirror(ticks), **kw)
    assert buys.height > 0
    times = ["start_time", "trough_time", "cross_time", "end_time", "peak_time", "tick_count", "status"]
    assert buys.select(times).equals(sells.select(times))
    for c in ("trough_price", "peak_price", "level"):
        assert np.allclose(buys[c].to_numpy(), 300 - sells[c].to_numpy())
    assert np.allclose(buys["move_pips"].to_numpy(), sells["move_pips"].to_numpy())


def test_both_sides_stacks_the_two_scans():
    start, end = datetime(2024, 3, 1, tzinfo=UTC), datetime(2024, 3, 23, tzinfo=UTC)
    ticks = _random_ticks(start, end, 6_000, seed=4)
    w = grid_windows(ticks, grid_starts(fx_week_opens(date(2024, 3, 1), date(2024, 3, 20)),
                                        timedelta(hours=4), timedelta(hours=1)))
    both = scan_moves(w, ticks, side="both", n_pips=15, pip=PIP)
    assert both.filter(pl.col("side") == "buy").drop("side").equals(buy_moves(w, ticks, n_pips=15, pip=PIP).drop("side"))
    assert both.filter(pl.col("side") == "sell").drop("side").equals(sell_moves(w, ticks, n_pips=15, pip=PIP).drop("side"))
    assert both["start_time"].is_sorted()
    with pytest.raises(ValueError):
        scan_moves(w, ticks, side="up", n_pips=15, pip=PIP)


#! ---- thresholds from a column ---------------------------------------------------
def test_column_thresholds():
    ticks = _ticks(
        [WK - timedelta(days=2), m(30), m(70), m(130), m(150), m(170), m(190)],
        [100.00, 100.30, 100.05, 100.05, 100.30, 100.60, 100.45],
    )
    w = _hour_windows(ticks)
    same = buy_moves(w.with_columns(pl.lit(20.0).alias("thr")), ticks, n_pips="thr", pip=PIP, price="bid")
    assert same.equals(buy_moves(w, ticks, n_pips=20, pip=PIP, price="bid"))
    # a big threshold in the first window, and none at all in the second, leaves the 02:00 move only
    thr = w.with_columns(pl.Series("thr", [50.0, None, 20.0, 20.0, 20.0, 20.0]))
    got = buy_moves(thr, ticks, n_pips="thr", pip=PIP, price="bid")
    assert got["start_time"].to_list() == [WK + timedelta(hours=2)]
    with pytest.raises(ValueError):
        buy_moves(w, ticks, n_pips="nope", pip=PIP)
    with pytest.raises(ValueError):
        buy_moves(w.with_columns(pl.lit(-1.0).alias("thr")), ticks, n_pips="thr", pip=PIP)


def test_add_range_threshold_only_looks_back():
    t = datetime(2024, 3, 4, tzinfo=UTC)
    w = pl.DataFrame({
        "t_start": [t + timedelta(hours=h) for h in range(6)],
        "t_end": [t + timedelta(hours=h + 2) for h in range(6)],
        "high": [1.10, 1.20, 1.40, 1.80, 2.60, 4.20],
        "low": [1.00, 1.00, 1.00, 1.00, 1.00, 1.00],
    })
    got = add_range_threshold(w, pip=0.1, k=2.0, lookback=timedelta(hours=3))
    # window i sees ends at or before its start; first end is 02:00, warm from 05:00
    assert got["threshold_pips"].to_list()[:5] == [None] * 5
    # at 05:00 the last end at or before is 05:00 (window 3), the 3h lookback holds windows 1..3: ranges 2, 4, 8
    assert got["threshold_pips"][5] == pytest.approx(2.0 * 4.0)
    assert got.columns == [*w.columns, "threshold_pips"]
    with pytest.raises(ValueError):
        add_range_threshold(w, pip=0.1, k=0)


#! ---- labels --------------------------------------------------------------------
def test_label_windows():
    t = datetime(2024, 3, 4, tzinfo=UTC)
    w = pl.DataFrame({"t_start": [t + timedelta(hours=h) for h in range(5)]})
    moves = pl.DataFrame({
        "side": ["buy", "sell"],
        "trough_time": [t + timedelta(hours=2, minutes=30), t + timedelta(hours=4)],
    })
    got = label_windows(w, moves, horizon=timedelta(hours=1))
    assert got["buy_ahead"].to_list() == [False, False, True, False, False]     # 01:00 is 1.5h out
    assert got["sell_ahead"].to_list() == [False, False, False, True, True]     # exactly 1h counts
    assert got["move_ahead"].to_list() == [False, False, True, True, True]
    assert got["next_buy"][3] is None
    # moves without a side are buy moves
    only = label_windows(w, moves.filter(pl.col("side") == "buy").drop("side"), horizon=timedelta(hours=1))
    assert "sell_ahead" not in only.columns and only["move_ahead"].equals(only["buy_ahead"])


#! ---- lake and plots -------------------------------------------------------------
def test_lake_moves_both_sides(tmp_path):
    from fxtlake.paths import Lake

    lake = Lake(root=tmp_path)
    ticks = _random_ticks(datetime(2023, 12, 18, tzinfo=UTC), datetime(2024, 1, 13, tzinfo=UTC), 8_000, seed=5)
    for year, part in ticks.group_by(pl.col("dtime").dt.year()):
        d = tmp_path / f"raw/source=dukascopy/market=forex/symbol=EURJPY/interval=TICK/year={year[0]}"
        d.mkdir(parents=True)
        part.write_parquet(d / f"EURJPY-{year[0]}.parquet")

    windows = lake_grid_windows(lake, "EURJPY", duration=timedelta(hours=4), dt=timedelta(hours=1))
    got = lake_moves(lake, "EURJPY", windows, n_pips=15)
    assert set(got["side"]) == {"buy", "sell"}
    assert got.drop("symbol").equals(scan_moves(windows, ticks, side="both", n_pips=15, pip=0.01))


def test_moves_figure_both_sides():
    ticks = _random_ticks(datetime(2024, 3, 1, tzinfo=UTC), datetime(2024, 3, 9, tzinfo=UTC), 20_000, seed=6)
    w = grid_windows(ticks, grid_starts(fx_week_opens(date(2024, 3, 1), date(2024, 3, 9)),
                                        timedelta(hours=4), timedelta(hours=1)))
    moves = scan_moves(w, ticks, side="both", n_pips=20, pip=PIP)
    assert set(moves["side"]) == {"buy", "sell"}
    mid = (pl.col("bidPrice") + pl.col("askPrice")) / 2
    bars = (
        ticks.with_columns(pl.col("dtime").cast(pl.Datetime("us", "UTC")).alias("time"), mid.alias("mid"))
        .group_by_dynamic("time", every="1m").agg(pl.col("mid").last().alias("mid_close"))
    )
    fig = plots.moves_figure(moves, bars, show_trough=True)
    names = [t.name for t in fig.data]
    assert names.count("level") == 2 and "trough" in names
    peak = fig.data[names.index("peak")]
    assert set(peak.marker.symbol) == {"triangle-up", "triangle-down"}
