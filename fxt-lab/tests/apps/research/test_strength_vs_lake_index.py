"""
The lake's fxew8 index (fxtlake.custom) agrees with the manual group's
experimental strength code. Moved here from fxt-lake: it needs both packages.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest
from click.testing import CliRunner

from fxtlake.apps.custom.cli import cli
from fxtlake.custom import load_series


def invoke(lake, *args, cmd=cli):
    return CliRunner().invoke(cmd, ["--lake", str(lake.root), *args], terminal_width=220)


#! copy of pairs_lake from fxt-lake/tests/conftest.py
@pytest.fixture
def pairs_lake(tmp_path):
    """ A lake with 1MIN bars (lake/derived, BarsMeta-stamped) for the 28 major pairs, 2013 and
        2014: two hours from Wednesday 10:00 UTC, random-walk currency values, so the pairs are
        consistent up to 0.05 bp of noise. `skip` = {pair: minutes without a bar}.
    """
    import numpy as np

    from fxtlake.custom import get_series
    from fxtlake.derived.bars import BAR_SCHEMA
    from fxtlake.models import BarsMeta, DatasetKey, InputRef, Transform, get_meta_io
    from fxtlake.paths import Lake, LakeKey

    defn = get_series("fxew8")
    lake = Lake(root=tmp_path / "lake")

    def add(years=(2013, 2014), *, minutes=120, skip=None, pairs=defn.pairs) -> Lake:
        for year in years:
            rng = np.random.default_rng(year)
            t0 = datetime(year, 1, 9, 10, tzinfo=UTC)
            times = pl.datetime_range(t0, t0 + timedelta(minutes=minutes - 1), "1m", time_unit="us", eager=True)
            v = {c: np.log(r) + np.cumsum(rng.normal(0, 1e-4, minutes)) for c, r in defn.reference.items()}
            for p in defn.pairs:
                mid = np.exp(v[p[:3]] - v[p[3:]] + rng.normal(0, 5e-6, minutes))
                if p not in pairs:
                    continue
                cols = {f"{s}_{x}": mid * (1 + d) for s, d in (("bid", -1e-5), ("ask", 1e-5), ("mid", 0.0))
                        for x in ("open", "high", "low", "close")}
                df = pl.DataFrame({"time": times, **cols, "bid_volume": 1.0, "ask_volume": 1.0, "tick_count": 3,
                                   "spread_mean": 1e-5, "spread_min": 1e-5, "spread_max": 1e-5})
                df = df.cast(dict(BAR_SCHEMA)).select(list(BAR_SCHEMA))
                if gone := (skip or {}).get(p):
                    df = df.with_row_index("i").filter(~pl.col("i").is_in(list(gone))).drop("i")
                key = LakeKey(source="dukascopy", market="forex", symbol=p, interval="1MIN", year=year)
                path = lake.derived.file(key)
                path.parent.mkdir(parents=True, exist_ok=True)
                get_meta_io().write(df, path, BarsMeta(
                    dataset=DatasetKey(source="dukascopy", market="forex", symbol=p, interval="1MIN"),
                    start=datetime(year, 1, 1, tzinfo=UTC), end=datetime(year + 1, 1, 1, tzinfo=UTC),
                    inputs=(InputRef(path="raw/fake", typeid="RawMeta@1", sha256="0"),),
                    transform=Transform(name="ticks_to_bars", version=1), rows=df.height), overwrite=True)
        return lake
    return add


def test_agrees_with_experimental_strength(pairs_lake):
    """ With every pair present, index changes = the returns-based strengths. """
    from fxtlab.apps.research.manual.common.strength import StrengthConfig, load_closes, pair_returns, strength_returns
    lake = pairs_lake([2013])
    assert invoke(lake, "build", "fxew8", "-y", "ALL").exit_code == 0
    cfg = StrengthConfig(interval="1MIN")
    old = strength_returns(pair_returns(load_closes(lake, cfg, [2013])), cfg)
    new = load_series(lake, "fxew8", interval="1MIN", wide="mid_close")
    for c in cfg.currencies:
        np.testing.assert_allclose(np.diff(np.log(new[c].to_numpy())), old[c].to_numpy()[1:], atol=1e-13)
