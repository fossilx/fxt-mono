""" manual/p05_wicktator trainer: weeks, no-peek candles, outcomes, scoring, journal, media import, the app. """
from __future__ import annotations

import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from fxtlake.paths import Lake, LakeKey
from fxtlab.apps.research.manual.common.strength import MAJORS
from fxtlab.apps.research.manual.p05_wicktator.export import extract_media, save_export
from fxtlab.apps.research.manual.p05_wicktator.trainer import (
    Journal, Week, candles, his_bias, index_levels, score, training_weeks, week_of, week_outcome,
)

FRI = datetime(2021, 7, 9, 21, tzinfo=UTC)
CCY = list(MAJORS)
PAIRS = sorted({a + b for k, a in enumerate(("EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY"))
                for b in ("EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY")[k + 1:]})


def _closes(start: datetime, hours: int, seed: int = 0, trend: dict[str, float] | None = None) -> pl.DataFrame:
    """ Hourly pair closes from per-currency log values (random walks, optional drift per currency). """
    rng = np.random.default_rng(seed)
    v = np.cumsum(rng.normal(0, 5e-4, (hours, len(CCY))), axis=0)
    for c, d in (trend or {}).items():
        v[:, CCY.index(c)] += d * np.arange(hours)
    t = pl.datetime_range(start, start + timedelta(hours=hours - 1), "1h", time_unit="us", time_zone="UTC", eager=True)
    return pl.DataFrame({"time": t, **{p: np.exp(v[:, CCY.index(p[:3])] - v[:, CCY.index(p[3:])]) for p in PAIRS}})


def test_weeks():
    assert week_of(datetime(2021, 7, 11, 22, tzinfo=UTC)).cutoff == FRI           # Sunday evening post
    assert week_of(datetime(2021, 7, 16, 20, 59, tzinfo=UTC)).cutoff == FRI       # still that week
    assert week_of(datetime(2021, 7, 16, 21, tzinfo=UTC)).cutoff == FRI + timedelta(days=7)
    assert Week(FRI).label == "w/c 2021-07-12" and Week(FRI).end == FRI + timedelta(days=7)
    s = pl.DataFrame({"time": [datetime(2021, 7, 12, 9, tzinfo=UTC), datetime(2021, 7, 13, tzinfo=UTC)]})
    c = pl.DataFrame({"time": [datetime(2021, 7, 20, tzinfo=UTC)]})
    assert [w.cutoff for w in training_weeks(s, c)] == [FRI, FRI + timedelta(days=7)]


def test_candles_never_peek_past_the_cutoff():
    lv = index_levels(_closes(FRI - timedelta(days=30), 24 * 40))
    cd = candles(lv, "EUR", "1d", until=FRI)
    assert cd["time"].max() < FRI
    full = candles(lv, "EUR", "4h")
    assert full["time"].max() > FRI
    # the last daily candle before the cutoff closes exactly on the last hourly close <= cutoff
    last = lv.filter(pl.col("close_time") <= FRI).tail(1)["EUR"][0]
    assert cd["close"][-1] == pytest.approx(last)


def test_outcome_and_score():
    closes = _closes(FRI - timedelta(days=40), 24 * 50, trend={"JPY": 2e-4, "GBP": -2e-4})
    lv = index_levels(closes)
    out = week_outcome(lv, Week(FRI))
    z = dict(out.select("currency", "z").iter_rows())
    assert z["JPY"] > 2 and z["GBP"] < -2
    his = pl.DataFrame({"currency": ["JPY", "GBP"], "bias": [1, 1]})
    sc = score({"JPY": 1, "GBP": -1, "EUR": 0}, his, out)
    r = {row["currency"]: row for row in sc.iter_rows(named=True)}
    assert r["JPY"]["you_hit"] and r["JPY"]["him_hit"]
    assert r["GBP"]["you_hit"] and r["GBP"]["him_hit"] is False
    assert r["EUR"]["you_z"] is None and r["EUR"]["him"] is None        # no view / no call: not scored
    calls = pl.DataFrame({"currency": ["JPY", "JPY", "GBP"], "bias": [1, -1, 0],
                          "time": [FRI + timedelta(days=2), FRI + timedelta(days=3), FRI - timedelta(days=1)]})
    hb = his_bias(calls, Week(FRI))
    assert hb.select("currency", "bias").rows() == [("JPY", -1)]          # last call in the week; GBP's was before


def test_journal(tmp_path):
    out = pl.DataFrame({"currency": CCY, "move_bp": [10.0] * 8, "z": [1.0, -1.0] * 4})
    j = Journal(tmp_path / "trainer" / "journal.parquet")
    assert j.scorecard().height == 0
    sc = score({"EUR": 1, "USD": 1}, pl.DataFrame({"currency": ["EUR"], "bias": [-1]}), out)
    j.record(Week(FRI), sc, "first")
    j.record(Week(FRI), sc, "again")                                       # replaces the week
    assert j.load().height == 8 and j.load()["note"].unique().to_list() == ["again"]
    j.record(Week(FRI + timedelta(days=7)), sc)
    card = {(r["who"], r["scope"]): r for r in j.scorecard().iter_rows(named=True)}
    assert card[("you", "all calls")]["calls"] == 4 and card[("you", "all calls")]["hit_rate"] == 0.5
    assert card[("him", "both called")]["hit_rate"] == 0.0 and card[("you", "both called")]["agreement"] == 0.0
    assert j.answered() == {"2021-07-09", "2021-07-16"}


def test_extract_media_only_copies_images(tmp_path):
    z = tmp_path / "x.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("site/media/12.jpg", b"jpg")
        f.writestr("site/media/a.PNG", b"png")
        f.writestr("site/media/6.pdf", b"pdf")
        f.writestr("site/media/evil name.jpg", b"x")
        f.writestr("site/static/logo.png", b"x")                         # not under media/
        f.writestr("site/media/../../escape.jpg", b"x")
    n = extract_media(z, tmp_path / "out")
    assert n == 2 and sorted(p.name for p in (tmp_path / "out").iterdir()) == ["12.jpg", "a.PNG"]
    assert not (tmp_path / "escape.jpg").exists()
    assert extract_media(z, tmp_path / "out") == 0                         # existing files are kept


#!-- the app, headless, on a small lake (the reveal needs a click; its logic is tested above)
def test_trainer_app_runs(tmp_path, monkeypatch):
    pytest.importorskip("marimo")
    lake = Lake(root=tmp_path / "lake")
    closes = _closes(datetime(2020, 12, 1, tzinfo=UTC), 24 * 140, seed=3)
    for p in PAIRS:
        for y in (2020, 2021):
            c = closes.filter(pl.col("time").dt.year() == y).select("time", pl.col(p).alias("mid_close"))
            bars = c.with_columns(pl.col("mid_close").alias("mid_open"), (pl.col("mid_close") * 1.0005).alias("mid_high"),
                                  (pl.col("mid_close") * 0.9995).alias("mid_low"))
            path = lake.derived.file(LakeKey(source="dukascopy", market="forex", symbol=p, interval="1HOUR", year=y))
            path.parent.mkdir(parents=True, exist_ok=True)
            bars.write_parquet(path)
    runs = tmp_path / "runs"
    import fxtlake.services
    from fxtlab.research import scopes
    monkeypatch.setattr(scopes, "runs_root", lambda: runs)
    monkeypatch.setattr(fxtlake.services, "get_lake", lambda: lake)
    from fxtlab.apps.research.manual.p05_wicktator import PROJECT
    msgs = pl.DataFrame({
        "id": [1, 2], "type": ["message"] * 2, "user": ["w"] * 2,
        "time": [datetime(2021, 3, 7, 22, tzinfo=UTC), datetime(2021, 3, 8, 9, tzinfo=UTC)],
        "text": ["https://www.tradingview.com/chart/JPYWCU/ndMZFasQ-VIP-JPY-INDEX-BULLISH/",
                 "https://www.tradingview.com/chart/EURJPY/sG1H0Ubk-VIP-EURJPY-SHORT/"],
        "media": [[], ["1.jpg"]], "page": ["p"] * 2,
    }).with_columns(pl.col("time").cast(pl.Datetime("us", "UTC")))
    save_export(msgs, PROJECT.paths().data.ensure().dir("export"))
    nb = Path(__file__).parents[3] / "src/fxtlab/apps/research/manual/p05_wicktator/notebooks/n02_trainer.marimo.py"
    import importlib.util
    spec = importlib.util.spec_from_file_location("n02_trainer", nb)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _outputs, defs = mod.app.run()
    assert defs["week"].label == "w/c 2021-03-08"
    assert defs["levels"].height > 1000 and defs["picks_form"].value is None
