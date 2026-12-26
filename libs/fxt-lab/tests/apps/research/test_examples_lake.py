from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from click.testing import CliRunner

from fxtlake.paths import Lake
from fxtlab.apps.research.examples.common.lake import (
    LakeSelection, choices, describe_columns, lake_keys, layers_for, summary,
)


def _bars(year: int, n: int = 200, seed: int = 0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    t0 = datetime(year, 1, 8, tzinfo=UTC)
    close = 150 * np.exp(np.cumsum(rng.normal(0, 1e-3, n)))
    return pl.DataFrame({
        "time": pl.datetime_range(t0, t0 + timedelta(hours=n - 1), "1h", time_unit="ms", time_zone="UTC", eager=True),
        "mid_open": close, "mid_high": close * 1.001, "mid_low": close * 0.999, "mid_close": close,
    })


def _ticks(year: int, n: int = 50) -> pl.DataFrame:
    t0 = datetime(year, 1, 8, tzinfo=UTC)
    return pl.DataFrame({
        "dtime": pl.datetime_range(t0, t0 + timedelta(seconds=n - 1), "1s", time_unit="ms", time_zone="UTC", eager=True),
        "bidPrice": [1.0] * n, "askPrice": [1.0002] * n,
    })


def _write(lake: Lake, layer: str, symbol: str, interval: str, year: int, df: pl.DataFrame) -> None:
    from fxtlake.paths import LakeKey
    key = LakeKey(source="dukascopy", market="forex", symbol=symbol, interval=interval, year=year)
    path = lake.layer(layer).file(key)
    path.parent.mkdir(parents=True)
    df.write_parquet(path)


@pytest.fixture
def lake(tmp_path) -> Lake:
    lk = Lake(root=tmp_path / "lake")
    for sym, years in (("EURJPY", (2023, 2024)), ("USDJPY", (2024,))):
        for y in years:
            _write(lk, "derived", sym, "1HOUR", y, _bars(y))
            _write(lk, "raw", sym, "TICK", y, _ticks(y))
    (lk.derived.root / "source=dukascopy/market=forex/symbol=GBPJPY/interval=1HOUR").mkdir(parents=True)  # empty dir
    return lk


def test_choices_come_from_files(lake):
    assert choices(lake, "symbol") == ["EURJPY", "USDJPY"]          # empty GBPJPY dir isn't offered
    assert choices(lake, "interval", symbol=["EURJPY"]) == ["1HOUR", "TICK"]
    assert choices(lake, "year", symbol=["EURJPY", "USDJPY"], interval="1HOUR") == [2023, 2024]
    assert choices(lake, "year", symbol="USDJPY", interval="1HOUR") == [2024]
    assert choices(lake, "interval", "raw") == ["TICK"]


def test_layers_for(lake):
    assert layers_for(lake, interval="TICK") == ["raw"]
    assert layers_for(lake, interval="1HOUR") == ["derived"]
    assert len(lake_keys(lake)) == 6


def test_selection_scan_and_summary(lake):
    sel = LakeSelection(layer="derived", source="dukascopy", market="forex",
                        symbols=("EURJPY", "USDJPY"), interval="1HOUR", years=(2023, 2024))
    assert len(sel.files(lake)) == 3                                  # USDJPY has no 2023
    s = summary(sel.scan(lake))
    assert s.select("symbol", "year", "rows").rows() == [("EURJPY", 2023, 200), ("EURJPY", 2024, 200), ("USDJPY", 2024, 200)]
    assert sel.scan(lake, limit=10).collect().height == 10
    d = describe_columns(sel.scan(lake).collect())
    assert d["column"].to_list()[0] == "mid_open" and "mean" in d.columns


def test_query_cli(lake, monkeypatch):
    from fxtlab.apps.research.examples.p01_query import cli as qcli
    monkeypatch.setattr(qcli, "get_lake", lambda: lake)
    r = CliRunner().invoke(qcli.cli, ["query", "-i", "eurjpy", "-t", "1HOUR", "-y", "2024", "-n", "5", "--auto"])
    assert r.exit_code == 0, r.output
    assert "derived: dukascopy/forex/EURJPY/1HOUR/2024" in r.output and "rows pulled: 5" in r.output

    r = CliRunner().invoke(qcli.cli, ["query", "-i", "EURJPY", "-y", "2024", "--auto"])
    assert r.exit_code != 0 and "1HOUR, TICK" in r.output             # interval missing: lists choices

    r = CliRunner().invoke(qcli.cli, ["query", "-i", "EURJPY", "-y", "2024"], input="TICK\n")
    assert r.exit_code == 0, r.output                                 # prompted for the interval
    assert "raw: dukascopy/forex/EURJPY/TICK/2024" in r.output

    r = CliRunner().invoke(qcli.cli, ["query", "-i", "GBPJPY", "--auto"])
    assert r.exit_code != 0 and "not in the lake" in r.output


def test_cusum_trace_matches_sample():
    from fxtlab.research.components.samplers import CusumSampler, cusum_trace
    from fxtlab.research.components.samplers.base import close_times
    from fxtlab.research.core import preview
    bars = _bars(2024, n=600, seed=3)
    s = CusumSampler(h=2.0)
    ev = preview(s, bars={"1HOUR": bars}).frame
    tr = cusum_trace(close_times(bars, s.bar_width), s)
    fired = tr.filter(pl.col("direction") != 0)
    assert ev.height == fired.height > 0
    assert ev["t0"].to_list() == fired["t"].to_list()
    assert ev["direction"].to_list() == fired["direction"].to_list()
    crossed = fired.select(pl.when(pl.col("direction") == 1).then(pl.col("s_up") > 2.0).otherwise(pl.col("s_dn") < -2.0))
    assert crossed.to_series().all()
