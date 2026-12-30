import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if hasattr(os, "geteuid") and os.geteuid() == 0:            # Chromium won't sandbox as root (CI, containers)
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from fxtlake.derived.bars import ticks_to_bars

LAKE_START = datetime(2024, 12, 30, tzinfo=UTC)            # crosses into 2025, so into a second file


@pytest.fixture(scope="session")
def lake_root(tmp_path_factory):
    """A small lake with four days of ticks for two pairs, and the minute bars made from them."""
    root = tmp_path_factory.mktemp("data") / "lake"
    rng = np.random.default_rng(3)
    for symbol, price, pip in (("EURUSD", 1.08, 1e-4), ("USDJPY", 150.0, 1e-2)):
        n = 4 * 24 * 60 * 4
        ms = np.sort(rng.choice(4 * 86_400_000, n, replace=False))
        bid = price + np.cumsum(rng.normal(0, 0.4, n)) * pip
        ticks = pl.DataFrame({
            "dtime": [LAKE_START + timedelta(milliseconds=int(x)) for x in ms],
            "bidPrice": bid, "askPrice": bid + rng.uniform(0.2, 2, n) * pip,
            "bidVolume": np.ones(n), "askVolume": np.ones(n),
        }).with_columns(pl.col("dtime").cast(pl.Datetime("ms", "UTC")))
        for (year,), part in ticks.group_by(pl.col("dtime").dt.year()):
            for layer, interval, data in (("raw", "TICK", part),
                                          ("derived", "1MIN", ticks_to_bars(part.lazy(), "1MIN").collect())):
                folder = (root / layer / "source=dukascopy" / "market=forex" / f"symbol={symbol}"
                          / f"interval={interval}" / f"year={year}")
                folder.mkdir(parents=True)
                data.write_parquet(folder / f"{symbol}-{year}.parquet")
    return root


@pytest.fixture
def toy(tmp_path, monkeypatch):
    """Puts the toy plugin in the config folder that tests use. Gives what it "downloaded" so far."""
    log = add_toy(tmp_path / "config", tmp_path, monkeypatch)
    return lambda: log.read_text().splitlines() if log.exists() else []


def add_toy(config, base, monkeypatch):
    (config / "plugins").mkdir(parents=True)
    shutil.copy(Path(__file__).with_name("toy_plugin.py"), config / "plugins" / "toy.py")
    monkeypatch.setenv("TOY_LOG", str(base / "toy.log"))
    return base / "toy.log"
