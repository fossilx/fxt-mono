""" research group `manual_studies`: sessions, stats, the breakout event table and study on synthetic bars. """
from __future__ import annotations

import ast
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from fxtlab.apps.research.cli import discover
from fxtlab.apps.research.manual_studies.common.results import StudyResults
from fxtlab.apps.research.manual_studies.common.sessions import OPENS, OpenTime, event_times
from fxtlab.apps.research.manual_studies.common.stats import (
    agreement_test, auc, bh_adjust, fit_logistic, predict_logistic, wilson,
)
from fxtlab.apps.research.manual_studies.p01_breakouts import PROJECT
from fxtlab.apps.research.manual_studies.p01_breakouts.config import BreakoutConfig
from fxtlab.apps.research.manual_studies.p01_breakouts.events import build_events
from fxtlab.apps.research.manual_studies.p01_breakouts.scan import ScanConfig, build_slots, scan_from_bars
from fxtlab.apps.research.manual_studies.p01_breakouts.study import shuffled_dates, study_from_bars

NOTEBOOKS = sorted((Path(__file__).parents[3] / "src" / "fxtlab" / "apps" / "research" / "manual_studies" / "p01_breakouts"
                    / "notebooks").glob("*.ju.py"))


#!-- synthetic minute bars
def _synth(years=(2019, 2020, 2021, 2022), seed=0, base=150.0, plant: float = 0.0,
           op: OpenTime = OPENS["london"]) -> pl.DataFrame:
    """ Random walk, busier 07-11 UTC. `plant` > 0 adds a drift of `plant` (price units) over the 60
        minutes after each open, in the direction of the 60 minutes before it. """
    rng = np.random.default_rng(seed)
    t0, t1 = datetime(years[0], 1, 1, tzinfo=UTC), datetime(years[-1] + 1, 1, 1, tzinfo=UTC)
    t = pl.datetime_range(t0, t1, "1m", closed="left", time_unit="us", time_zone="UTC", eager=True)
    t = t.filter(t.dt.weekday() <= 5)
    hour = t.dt.hour().to_numpy()
    r = rng.normal(0, 1, len(t)) * np.where((hour >= 7) & (hour < 11), 0.012, 0.006)
    if plant:
        tu = t.dt.epoch("us").to_numpy()
        for d in event_times(op, t0.date(), t1.date())["t0"]:
            i0 = int(np.searchsorted(tu, int(d.timestamp() * 1e6)))
            if 60 <= i0 < len(r) - 60:
                r[i0:i0 + 60] += np.sign(r[i0 - 60:i0].sum()) * plant / 60
    c = base + np.cumsum(r)
    o = np.r_[base, c[:-1]]
    return pl.DataFrame({"time": t, "open": o, "high": np.maximum(o, c) + 0.001, "low": np.minimum(o, c) - 0.001,
                         "close": c, "spread": np.full(len(t), 0.02)})


def _hand_bars() -> pl.DataFrame:
    """ 2024-01-15 (London 08:00 = 08:00 UTC): flat at 150 before t0 with a 10-pip box (1-pip bars elsewhere), then +1 pip a minute. """
    start = datetime(2023, 12, 1, tzinfo=UTC)
    t = pl.datetime_range(start, datetime(2024, 1, 16, tzinfo=UTC), "1m", closed="left", time_unit="us",
                          time_zone="UTC", eager=True)
    t0 = datetime(2024, 1, 15, 8, tzinfo=UTC)
    tm = t.to_numpy()
    mins = ((tm - np.datetime64(t0.replace(tzinfo=None))) / np.timedelta64(1, "m")).astype(float)
    close = np.where(mins < 0, 150.0, 150.0 + 0.01 * (mins + 1))
    o = np.where(mins <= 0, 150.0, 150.0 + 0.01 * mins)
    wick = np.where((mins >= -60) & (mins < 0), 0.05, 0.005)  # a 10-pip box, 1-pip bars elsewhere
    hi, lo = np.maximum(o, close) + wick, np.minimum(o, close) - wick
    return pl.DataFrame({"time": t, "open": o, "high": hi, "low": lo, "close": close, "spread": np.full(len(t), 0.03)})


#!-- layout
def test_group_is_discovered():
    assert discover()["manual_studies"] == ["p01_breakouts"]
    assert PROJECT.key == "manual_studies/p01_breakouts"
    assert "results" in PROJECT.data_dirs


#!-- sessions
def test_london_open_follows_dst():
    op = OPENS["london"]
    assert op.utc(date(2024, 1, 15)).hour == 8
    assert op.utc(date(2024, 7, 15)).hour == 7
    ny = OpenTime.parse("America/New_York 08:00")
    assert ny.utc(date(2024, 1, 15)).hour == 13 and ny.utc(date(2024, 7, 15)).hour == 12
    ev = event_times(op, date(2024, 1, 13), date(2024, 1, 21))
    assert ev["date"].dt.weekday().to_list() == [1, 2, 3, 4, 5]  # polars: Monday = 1


def test_config_hash_and_validation():
    a, b = BreakoutConfig(), BreakoutConfig(open="Europe/London 07:00")
    assert a.hash != b.hash and a.hash == BreakoutConfig().hash
    with pytest.raises(ValueError):
        BreakoutConfig(model_horizon=7)
    with pytest.raises(ValueError):
        BreakoutConfig(open="Mars/Olympus 08:00")


#!-- stats
def test_stats_basics():
    lo, hi = wilson(50, 100)
    assert lo < 0.5 < hi and abs((lo + hi) / 2 - 0.5) < 1e-9
    q = bh_adjust(np.array([0.01, 0.04, 0.03, 0.5, np.nan]))
    assert np.allclose(q[:4], [0.04, 0.16 / 3, 0.16 / 3, 0.5])
    assert np.isnan(q[4])
    assert auc(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.8, 0.9])) == 1.0
    rng = np.random.default_rng(0)
    X = rng.normal(size=(500, 2))
    y = (X[:, 0] + 0.1 * rng.normal(size=500) > 0).astype(float)
    w = fit_logistic(X, y, l2=1.0)
    assert w[1] > 1 and abs(w[2]) < w[1] / 5
    assert auc(y, predict_logistic(w, X)) > 0.95


def test_agreement_test_null_and_signal():
    rng = np.random.default_rng(1)
    s = rng.choice([-1, 1], 600)
    noise = agreement_test(s, rng.normal(size=600), rng=rng)
    assert noise.p > 0.01
    sig = agreement_test(s, s + rng.normal(scale=1.2, size=600), rng=rng)
    assert sig.effect > 0.1 and sig.p < 0.01


#!-- events
def test_event_row_on_a_hand_made_day():
    cfg = BreakoutConfig(symbols=("GBPJPY",), cross_symbols=(), keep_paths=True, hit_pips=(10, 30))
    ev = build_events({"GBPJPY": _hand_bars()}, cfg)
    r = ev.frame.filter(pl.col("date") == date(2024, 1, 15)).row(0, named=True)
    assert r["entry"] == pytest.approx(150.0)
    assert r["ret_60"] == pytest.approx(0.0)
    assert r["box_pips"] == pytest.approx(10.0)
    assert r["fwd_60_pips"] == pytest.approx(60.0)
    assert r["mae_60"] == pytest.approx(-0.5)
    assert r["up_10_min"] == pytest.approx(10.0) and r["dn_10_min"] is None and r["first_10"] == 1
    assert r["brk_side"] == 1 and r["brk_min"] == pytest.approx(5.0)  # first high above 150.05 (bar 4, closes at 5)
    assert r["brk_follow_pips"] == pytest.approx(240.0 - 5.0)
    assert r["spread_pips"] == pytest.approx(3.0)
    assert ev.paths.shape == (ev.frame.height, len(ev.offsets))
    i = ev.frame["date"].to_list().index(date(2024, 1, 15))
    assert ev.paths[i, list(ev.offsets).index(30)] == pytest.approx(30.0, abs=1e-3)


#!-- study
@pytest.fixture(scope="module")
def noise_study():
    bars = {"GBPJPY": _synth(seed=1), "EURJPY": _synth(seed=2)}
    return study_from_bars(bars, BreakoutConfig(symbols=("GBPJPY",), cross_symbols=("EURJPY",), n_shuffles=50))


def test_study_runs_and_saves(noise_study, tmp_path):
    st = noise_study
    assert st.holdout_from == 2022
    assert set(st.frame["split"].unique()) == {"train", "test"}
    assert any(c.startswith("x_EURJPY_ret_") for c in st.frame.columns)
    j = list(st.events.offsets).index(60)                       # paths stay row-aligned after the cross joins
    assert np.allclose(st.events.paths[:, j], st.frame["fwd_60_pips"].to_numpy(), atol=1e-3)
    assert st.tests.height > 50 and st.tests["q_train"].min() >= st.tests["p_train"].min()
    assert set(st.model.summary["features"]) == {"own", "own+cross"}
    res = st.results()
    back = StudyResults.load(res.save(tmp_path))
    assert back.config_hash == st.cfg.hash and back.tables["tests"].height == st.tests.height
    assert "## tests" in back.brief()
    assert st.conclusions()


def test_planted_continuation_is_found_and_placebo_is_quiet():
    bars = {"GBPJPY": _synth(seed=3, plant=0.25)}
    cfg = BreakoutConfig(symbols=("GBPJPY",), cross_symbols=(), n_shuffles=100)
    st = study_from_bars(bars, cfg)
    cont = st.tests.filter((pl.col("family") == "continuation") & (pl.col("w") == 60) & (pl.col("h") == 60)
                           & (pl.col("str") == 0))
    assert cont["verdict"][0] == "confirmed", cont
    placebo = shuffled_dates(st, seed=1)
    fake = placebo.tests.filter(pl.col("uses_pre") & (pl.col("verdict") != "not significant"))
    assert fake.height <= 2, fake


def test_cli_dispatch():
    from click.testing import CliRunner

    from fxtlab.apps.research.cli import cli
    r = CliRunner().invoke(cli, ["manual_studies", "p01_breakouts", "run", "--help"])
    assert r.exit_code == 0, r.output
    assert "--open" in r.output


#!-- time-of-day scan
def test_scan_slot_row_on_a_hand_made_day():
    cfg = ScanConfig(symbols=("GBPJPY",), first_slot="08:00", last_slot="08:00")
    fr = build_slots({"GBPJPY": _hand_bars()}, cfg)
    r = fr.filter(pl.col("date") == date(2024, 1, 15)).row(0, named=True)
    assert r["slot_label"] == "08:00" and r["weekday"] == "Mon"
    assert r["pre_ret"] == pytest.approx(0.0) and r["pre_range"] == pytest.approx(10.0)
    assert r["post_ret"] == pytest.approx(60.0)
    assert r["brk_side"] == 1 and r["brk_min"] == pytest.approx(5.0)
    assert r["brk_follow"] == pytest.approx(55.0)
    assert r["spread_pips"] == pytest.approx(3.0)


def test_scan_finds_the_planted_slot(tmp_path):
    cfg = ScanConfig(symbols=("GBPJPY",), first_slot="06:00", last_slot="11:00", by_weekday=False)
    sc = scan_from_bars({"GBPJPY": _synth(seed=3, plant=0.25)}, cfg)
    assert sc.holdout_from == 2022
    hit = sc.tests.filter((pl.col("family") == "continuation") & (pl.col("slot_label") == "08:00"))
    assert hit["verdict"][0] == "confirmed", hit
    assert hit["effect_train"][0] > 0.1
    pb = sc.placebo(seed=1).filter(pl.col("family") == "continuation")
    assert pb["verdict"].is_in(["confirmed", "holds direction", "fails holdout"]).sum() <= 1
    back = StudyResults.load(sc.results().save(tmp_path))
    assert back.tables["tests"].height == sc.tests.height and "placebo_tests" in back.tables
    assert sc.conclusions()


def test_scan_on_noise_passes_little_continuation():
    cfg = ScanConfig(symbols=("GBPJPY",), step=30)
    sc = scan_from_bars({"GBPJPY": _synth(seed=5)}, cfg)
    cont = sc.tests.filter(pl.col("family") == "continuation")
    assert cont["verdict"].is_in(["confirmed", "holds direction", "fails holdout"]).sum() <= 2
    assert set(sc.tests["weekday"].unique()) == {"all", "Mon", "Tue", "Wed", "Thu", "Fri"}


#!-- notebooks
@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_notebook_is_jupytext_percent_and_compiles(path):
    jupytext = pytest.importorskip("jupytext")
    nb = jupytext.read(path)
    assert nb.metadata["jupytext"]["formats"] == "ipynb,.ju.py:percent"
    code = [c.source for c in nb.cells if c.cell_type == "code"]
    assert len(code) > 20
    for src in code:
        ast.parse(src)


def test_found_notebooks():
    assert [p.name for p in NOTEBOOKS] == ["n01_breakouts.ju.py", "n02_time_scan.ju.py"]
