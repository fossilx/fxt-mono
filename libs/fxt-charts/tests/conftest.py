import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if hasattr(os, "geteuid") and os.geteuid() == 0:                # Chromium won't sandbox as root (CI, containers)
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

from fxtcharts.core.bars import Bars
from fxtcharts.core.feed import ReplayFeed
from fxtcharts.core.source import Instrument
from fxtcharts.demo.synthetic import SyntheticSource


class SliceSource:
    """The synthetic data cut to a range of minutes, to build a world where the future doesn't exist."""

    name = "slice"

    def __init__(self, base: SyntheticSource, stop: int):
        self.base, self.stop = base, stop

    def instruments(self) -> list[Instrument]:
        return self.base.instruments()

    resolution = 60

    def bars(self, symbol: str) -> Bars:
        m = self.base.bars(symbol)
        return m[: int(np.searchsorted(m.time, self.stop))]


@pytest.fixture(scope="session")
def source():
    return SyntheticSource()


@pytest.fixture
def feed(source):
    return ReplayFeed(source, 1_741_781_640)            # Wed 2025-03-12 12:14 UTC, mid-bar everywhere


@pytest.fixture
def cut():
    return SliceSource
