"""Plots of buy moves (fxtlab.research.plots.moves_figure / lake_moves_figure)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.research import plots
from fxtlab.research.aggregators import buy_moves, fx_week_opens, grid_starts, grid_windows

TICK_SCHEMA = {
    "dtime": pl.Datetime("ms", "UTC"),
    "bidPrice": pl.Float64,
    "askPrice": pl.Float64,
    "bidVolume": pl.Float64,
    "askVolume": pl.Float64,
}


def _ticks(start: datetime, end: datetime, n: int, seed: int = 1) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    offs = np.sort(rng.integers(0, int((end - start).total_seconds() * 1000), n))
    bid = 150 + np.cumsum(rng.normal(0, 0.02, n))
    return pl.DataFrame({
        "dtime": [start + timedelta(milliseconds=int(o)) for o in offs],
        "bidPrice": bid, "askPrice": bid + 0.02, "bidVolume": 1.0, "askVolume": 1.0,
    }, schema=TICK_SCHEMA)


def _minute_bars(ticks: pl.DataFrame) -> pl.DataFrame:
    mid = (pl.col("bidPrice") + pl.col("askPrice")) / 2
    return (
        ticks.with_columns(pl.col("dtime").cast(pl.Datetime("us", "UTC")).alias("time"), mid.alias("mid"))
        .group_by_dynamic("time", every="1m")
        .agg(pl.col("mid").first().alias("mid_open"), pl.col("mid").max().alias("mid_high"),
             pl.col("mid").min().alias("mid_low"), pl.col("mid").last().alias("mid_close"))
    )


@pytest.fixture(scope="module")
def data():
    ticks = _ticks(datetime(2024, 3, 1, tzinfo=UTC), datetime(2024, 3, 23, tzinfo=UTC), 30_000)
    windows = grid_windows(ticks, grid_starts(fx_week_opens(date(2024, 3, 1), date(2024, 3, 20)),
                                              timedelta(hours=4), timedelta(hours=1)))
    moves = buy_moves(windows, ticks, n_pips=30, pip=0.01)
    return ticks, _minute_bars(ticks), moves


def test_moves_figure_shades_moves_in_range(data):
    _, bars, moves = data
    start, end = datetime(2024, 3, 11, tzinfo=UTC), datetime(2024, 3, 14, tzinfo=UTC)
    fig = plots.moves_figure(moves, bars, start=start, end=end, show_windows=True)
    inside = moves.filter((pl.col("end_time").is_null() | (pl.col("end_time") >= start))
                          & (pl.col("start_time") <= end))
    assert inside.height > 0
    assert len(fig.layout.shapes) == 2 * inside.height              # move + its window
    names = [t.name for t in fig.data]
    assert names[:3] == ["price", "level", "peak"] and names[3:] in ([], ["end"])
    assert len(fig.data[2].x) == inside.height
    assert fig.layout.xaxis.range[0] == start and fig.layout.xaxis.range[1] == end


def test_moves_figure_without_range_or_moves(data):
    _, bars, moves = data
    fig = plots.moves_figure(moves.head(0), bars)
    assert len(fig.layout.shapes) == 0 and [t.name for t in fig.data] == ["price"]
    with pytest.raises(ValueError):
        plots.moves_figure(moves, bars, start=datetime(2030, 1, 1, tzinfo=UTC))


def test_lake_moves_figure(tmp_path, data):
    from fxtlake.paths import Lake

    _, bars, moves = data
    d = tmp_path / "derived/source=dukascopy/market=forex/symbol=EURJPY/interval=1MIN/year=2024"
    d.mkdir(parents=True)
    bars.write_parquet(d / "EURJPY-2024.parquet")
    start, end = datetime(2024, 3, 4, tzinfo=UTC), datetime(2024, 3, 6, tzinfo=UTC)
    fig = plots.lake_moves_figure(Lake(root=tmp_path), "EURJPY", moves, start=start, end=end)
    assert fig.layout.title.text == "EURJPY buy moves"
    assert min(fig.data[0].x) >= start and max(fig.data[0].x) <= end + timedelta(minutes=1)
