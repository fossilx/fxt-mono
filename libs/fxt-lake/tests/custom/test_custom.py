"""
fxtlake.custom: the lake/custom layer, and fxew8 (equal-weighted currency indices).
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlake.custom import (
    SERIES, CurrencyIndexDef, check_series, get_series, load_series, run_series, series_state,
)
from fxtlake.custom.build import _load_closes, input_files, output_files
from fxtlake.derived.jobs import JOBS, Outcome, State
from fxtlake.models import SeriesMeta, get_meta_io
from fxtlake.paths import CustomKey, LakeType, PartitionNotFound

FX = SERIES["fxew8"]
SRC = "dukascopy"

#: definition hashes of series that exist in real lakes. A change here means the numbers behind
#: an existing name changed: register a new name instead of updating the hash.
PINNED = {"fxew8": "d09832df7fa7"}


def build(lake, year=2013, defn=FX, **kw):
    runs = [run_series(lake, defn, SRC, iv, year, **kw) for iv in defn.intervals]
    for r in runs:
        assert r.outcome is Outcome.PASSED, (r.error, r.report.failed)
    return lake


def direct(closes: pl.DataFrame, ccy: str) -> np.ndarray:
    """ The index straight from its formula. """
    logs = []
    for p in FX.pairs:
        if ccy in (p[:3], p[3:]):
            x = np.log(closes[p].to_numpy()) - np.log(FX.reference[p[:3]] / FX.reference[p[3:]])
            logs.append(x if p[:3] == ccy else -x)
    return 100 * np.exp(np.mean(logs, axis=0))


# ---- definition -------------------------------------------------------------------

def test_definitions_are_pinned():
    assert {n: d.definition_hash for n, d in SERIES.items()} == PINNED


def test_hash_covers_parameters_only():
    assert FX.model_copy(update={"description": "x", "first_year": 2020}).definition_hash == FX.definition_hash
    assert FX.model_copy(update={"max_stale_min": 4}).definition_hash != FX.definition_hash


@pytest.mark.parametrize("change, msg", [
    ({"pairs": FX.pairs[:-1]}, "exactly once"),
    ({"pairs": (*FX.pairs[:-1], "USDEUR")}, "exactly once"),
    ({"min_pairs": 3}, "min_pairs"),
    ({"intervals": ("1HOUR",)}, "start with 1MIN"),
])
def test_bad_definitions(change, msg):
    with pytest.raises(ValueError, match=msg):
        CurrencyIndexDef(**{**FX.model_dump(), **change})


def test_get_series():
    assert get_series("FXEW8") is FX
    with pytest.raises(KeyError, match="known"):
        get_series("nope")


# ---- numbers ----------------------------------------------------------------------

def test_matches_formula_and_layout(pairs_lake):
    lake = build(pairs_lake())
    closes = _load_closes(input_files(lake, FX, SRC, "1MIN", 2013))
    for c in FX.out_symbols:
        df = load_series(lake, "fxew8", c, interval="1MIN", years=[2013])
        assert df.schema == FX.schema() and df.height == 120
        np.testing.assert_allclose(df["mid_close"].to_numpy(), direct(closes, c), rtol=1e-12)
    path = lake.custom.file(CustomKey(series="fxew8", source=SRC, symbol="EUR", interval="1HOUR", year=2013))
    assert path.relative_to(lake.root).as_posix() == (
        "custom/series=fxew8/source=dukascopy/symbol=EUR/interval=1HOUR/year=2013/fxew8-EUR-2013.parquet")
    assert path.exists() and lake.key_of(path)[0] is LakeType.CUSTOM


def test_100_at_reference_rates_and_direction():
    t = pl.datetime_range(pl.datetime(2013, 1, 9, 10), pl.datetime(2013, 1, 9, 10, 1), "1m",
                          time_unit="us", time_zone="UTC", eager=True)
    r = FX.reference
    #! second minute: JPY gains 1% against everything
    val = {c: [x, x * (1.01 if c == "JPY" else 1.0)] for c, x in r.items()}
    closes = pl.DataFrame({"time": t, **{p: [val[p[:3]][k] / val[p[3:]][k] for k in (0, 1)] for p in FX.pairs}})
    out = FX.compute(closes)
    for c, df in out.items():
        a, b = df["mid_close"]
        assert a == pytest.approx(100)
        assert b == pytest.approx(101 if c == "JPY" else 100 * 1.01 ** (-1 / 7))


def test_hour_bars(pairs_lake):
    lake = build(pairs_lake())
    m = load_series(lake, "fxew8", "JPY", interval="1MIN", years=[2013])
    h = load_series(lake, "fxew8", "JPY", interval="1HOUR", years=[2013])
    assert h.height == 2
    first = m.head(60)
    assert h.row(0, named=True) == {
        "time": first["time"][0], "mid_open": first["mid_close"][0], "mid_high": first["mid_close"].max(),
        "mid_low": first["mid_close"].min(), "mid_close": first["mid_close"][-1],
        "pairs": first["pairs"].min(), "fit_rms_bp": first["fit_rms_bp"].max()}


def test_gaps(pairs_lake):
    """ Short gap: last close carried. Longer: the pair is left out, the index barely moves.
        Too few pairs for one currency: no row for anyone. """
    full = load_series(build(pairs_lake([2013])), "fxew8", "NZD", interval="1MIN")
    nzd = [p for p in FX.pairs if "NZD" in p]
    skip = {"NZDCHF": range(20, 30), **{p: range(60, 70) for p in nzd[:3] if p != "NZDCHF"}}
    assert len([p for p in skip if p != "NZDCHF"]) == 3
    lake = build(pairs_lake([2013], skip=skip))
    df = load_series(lake, "fxew8", "NZD", interval="1MIN")
    t0 = full["time"][0]
    at = lambda i: df.filter(pl.col("time") == t0 + timedelta(minutes=i))
    assert [at(i)["pairs"][0] for i in (19, 20, 22, 23, 29, 30)] == [28, 28, 28, 27, 27, 28]
    #! pair left out: within the pairs' own disagreement (0.05 bp noise)
    assert at(25)["mid_close"][0] == pytest.approx(full["mid_close"][25], rel=1e-5)
    #! NZD down to 4 pairs from minute 63 (carried 3 minutes): nobody gets a row
    gone = {t0 + timedelta(minutes=i) for i in range(63, 70)}
    assert set(full["time"]) - set(df["time"]) == gone
    assert set(load_series(lake, "fxew8", "EUR", interval="1MIN")["time"]) == set(df["time"])


def test_causal(pairs_lake):
    """ Changing the future never changes past values. """
    lake = pairs_lake([2013], skip={"EURUSD": range(50, 58)})
    closes = _load_closes(input_files(lake, FX, SRC, "1MIN", 2013))
    cut = closes["time"][60]
    later = closes.with_columns(pl.when(pl.col("time") > cut).then(pl.col(p) * 2).otherwise(pl.col(p)).alias(p)
                                for p in ("EURUSD", "USDJPY"))
    a, b = FX.compute(closes), FX.compute(later)
    for c in FX.out_symbols:
        assert a[c].filter(pl.col("time") <= cut).equals(b[c].filter(pl.col("time") <= cut))
    assert not a["EUR"].equals(b["EUR"])


# ---- state, metadata, checks ------------------------------------------------------

def test_meta(pairs_lake):
    lake = build(pairs_lake([2013]))
    m1, m2 = (get_meta_io().read_meta(output_files(lake, FX, SRC, iv, 2013)["EUR"]) for iv in FX.intervals)
    assert isinstance(m1, SeriesMeta) and m1.passed and len(m1.inputs) == 28
    assert m1.definition == FX.definition() and m1.definition_hash == FX.definition_hash
    assert [r.path for r in m2.inputs] == [
        "custom/series=fxew8/source=dukascopy/symbol=EUR/interval=1MIN/year=2013/fxew8-EUR-2013.parquet"]


def test_states(pairs_lake):
    lake = pairs_lake([2013])
    state = lambda iv="1MIN", d=FX: series_state(lake, d, SRC, iv, 2013)
    assert state()[0] is State.MISSING
    build(lake)
    assert state() == state("1HOUR") == (State.CURRENT, "")

    outs = output_files(lake, FX, SRC, "1HOUR", 2013)
    outs["CAD"].unlink()
    assert state("1HOUR") == (State.MISSING, "no file for CAD")
    assert run_series(lake, FX, SRC, "1HOUR", 2013).outcome is Outcome.PASSED

    pairs_lake([2013], minutes=100, pairs=("EURUSD",))                  # input replaced
    st, why = state()
    assert st is State.STALE and "input changed" in why and "EURUSD" in why
    assert state("1HOUR")[0] is State.CURRENT                           # until 1MIN is rebuilt
    run_series(lake, FX, SRC, "1MIN", 2013)
    assert state()[0] is State.CURRENT and state("1HOUR")[0] is State.STALE


def test_new_method_version_is_stale(pairs_lake, monkeypatch):
    lake = build(pairs_lake([2013]))
    monkeypatch.setattr(CurrencyIndexDef, "TRANSFORM", ("currency_index_ew", 99))
    st, why = series_state(lake, FX, SRC, "1MIN", 2013)
    assert st is State.STALE and "currency_index_ew@1" in why
    assert run_series(lake, FX, SRC, "1MIN", 2013).outcome is Outcome.PASSED


def test_changed_definition_is_refused(pairs_lake):
    lake = build(pairs_lake())
    changed = FX.model_copy(update={"max_stale_min": 10})
    assert series_state(lake, changed, SRC, "1MIN", 2013)[0] is State.STALE
    run = run_series(lake, changed, SRC, "1MIN", 2014)                  # another year, same name
    assert run.outcome is Outcome.BLOCKED and "input/name still means the same definition" in run.report.failed


def test_missing_pair_blocks_unless_forced(pairs_lake):
    lake = pairs_lake([2013], pairs=FX.pairs[:-1])
    run = run_series(lake, FX, SRC, "1MIN", 2013)
    assert run.outcome is Outcome.BLOCKED and "CHFJPY" in run.report.failed["input/every input file exists"].detail
    assert not lake.custom.scan()

    assert run_series(lake, FX, SRC, "1MIN", 2013, force=True).outcome is Outcome.FAILED
    assert series_state(lake, FX, SRC, "1MIN", 2013)[0] is State.FAILED
    with pytest.raises(ValueError, match="failed its checks"):
        load_series(lake, "fxew8", "EUR", interval="1MIN")
    assert load_series(lake, "fxew8", "EUR", interval="1MIN", allow_failed=True)["pairs"].unique().to_list() == [27]
    pairs_lake([2013])                                                  # the pair arrives
    assert series_state(lake, FX, SRC, "1MIN", 2013)[0] is State.STALE


# ---- loading, neighbours ----------------------------------------------------------

def test_load(pairs_lake):
    lake = pairs_lake()
    with pytest.raises(PartitionNotFound, match="custom build"):
        load_series(lake, "fxew8", "EUR")
    build(lake, 2013)
    build(lake, 2014)
    assert load_series(lake, "fxew8", "EUR")["time"].dt.year().unique().sort().to_list() == [2013, 2014]
    assert load_series(lake, "fxew8", years=[2014])["symbol"].unique(maintain_order=True).to_list() == list(FX.out_symbols)
    wide = load_series(lake, "fxew8", ["USD", "JPY"], wide="mid_close")
    assert wide.columns == ["time", "USD", "JPY"] and wide.height == 4
    with pytest.raises(KeyError, match="EURUSD"):
        load_series(lake, "fxew8", "EURUSD")
    assert lake.scan_df("custom", series="fxew8", symbol="EUR", interval="1HOUR").height == 4


def test_derived_jobs_dont_see_custom_files(pairs_lake):
    lake = pairs_lake([2013])
    before = JOBS["bars-1hour"].scan(lake)
    build(lake)
    assert JOBS["bars-1hour"].scan(lake) == before and len(before) == 28


def test_check_series(pairs_lake):
    lake = build(pairs_lake())
    got = {(f.interval, f.year): f for f in check_series(lake, today=date(2015, 1, 5))}
    assert [got["1MIN", y].status for y in (2013, 2014, 2015)] == ["ok", "missing", "blocked"]
    assert got["1HOUR", 2014].status == "blocked"
    assert got["1MIN", 2014].fix == "pixi run custom build fxew8 -y 2014"
    assert check_series(lake, names={"EURJPY"}) == []
    assert len(check_series(lake, names={"FXEW8"}, years={2013})) == 2
