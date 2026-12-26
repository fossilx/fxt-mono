from __future__ import annotations

import pytest

from fxtlake.core.io.hash_cache import sha256_uncached
from fxtlab.research.core import Research
from fxtlab.research.scopes import Project


@pytest.fixture
def runs(tmp_path):
    return tmp_path / "runs"


@pytest.fixture
def paths(runs):
    return Project("examples", "p99_test").paths(root=runs)


@pytest.fixture
def research_for(lake_source):
    def make(paths):
        return Research(paths.research, store=lake_source.store, hasher=sha256_uncached)
    return make


@pytest.fixture
def lake_years(bar_writer, hourly_years, ohlc_maker):
    """ 2018–2021 hourly bars for EURJPY and (a different path) USDJPY in the test lake. """
    from datetime import UTC, datetime
    bar_writer("EURJPY", hourly_years)
    bar_writer("USDJPY", ohlc_maker(datetime(2018, 1, 1, tzinfo=UTC), hourly_years.height, seed=9))
    return hourly_years
