"""Currency Strength (spec 21) and the app features it brought: timeframe choices, several series,
row calls, page context from settings, the session change log, and custom lake series."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import polars as pl
import pyarrow.parquet as pq
import pytest

from fxt_journal.app.service import JournalService, NavigationError
from fxt_journal.app.store import SqliteStore
from fxt_journal.core.data import Interval
from fxt_journal.core.model import Side
from fxt_journal.core.panels import ChartState
from fxt_journal.sources import SourceRegistry
from fxt_journal.sources.lake import LakeType
from fxt_journal.strategies.currency_strength import CurrencyStrength

PARAMS = {"first_week": "2024-01-08", "last_week": "2024-02-05", "data_seed": 3}
SECTION = "strategy:currency_strength"
UTC = timezone.utc


def service(tmp_path=None, **kw) -> JournalService:
    svc = JournalService(store=SqliteStore(tmp_path) if tmp_path else None, **kw)
    svc.strategies["currency_strength"] = CurrencyStrength
    return svc


def test_params_and_pages():
    svc = service()
    info = svc.create_session("cs", "currency_strength", {**PARAMS, "currencies": ["JPY", "EUR", "JPY"]})
    s = svc._session(info.id)
    assert s.params.currencies == ["EUR", "JPY"]                       # canonical order, no duplicates
    view = svc.load_period(info.id, info.current_period_id)
    assert [r.id for r in view.rows] == ["strength", "ccy-eur", "ccy-jpy", "calls"]
    assert view.row("ccy-eur").call.key == "eur"
    st = ChartState.model_validate(view.row("strength").analysis.state)
    assert st.series == ["fxew8:EUR", "fxew8:JPY"] and st.interval is Interval.H1
    assert set(st.choices) == {Interval.M15, Interval.H1, Interval.H4, Interval.D1}
    bars = svc.bars(info.id, view.id, Side.ANALYSIS, "strength")
    assert [ln["name"] for ln in bars.lines] == ["EUR", "JPY"] and bars.anchor == view.analysis_start.timestamp()
    with pytest.raises(Exception):
        service().create_session("x", "currency_strength", {**PARAMS, "currencies": []})


def test_timeframe_switch_and_owned_keys():
    svc = service()
    info = svc.create_session("cs", "currency_strength", PARAMS)
    pid = info.current_period_id
    svc.save_panel_state(info.id, pid, "ccy-eur", Side.ANALYSIS,
                         {"interval": "1D", "viewports": {"1H": {"from_time": 1.0, "to_time": 2.0}},
                          "symbol": "HACK", "range": {"start": "2000-01-01T00:00:00Z", "end": "2030-01-01T00:00:00Z"}})
    state = svc.load_period(info.id, pid).row("ccy-eur").analysis.state
    assert state["interval"] == "1D" and state["symbol"] == "fxew8:EUR"     # the strategy owns the symbol
    assert state["viewports"]["1H"]["to_time"] == 2.0
    b = svc.bars(info.id, pid, Side.ANALYSIS, "ccy-eur")
    assert b.interval == "1D" and 200 < len(b.bars) < 270                    # 52 weeks of daily bars
    with pytest.raises(ValueError):                                         # not one of the choices
        svc.save_panel_state(info.id, pid, "ccy-eur", Side.ANALYSIS, {"interval": "1M"})
    # a changed setting applies to periods that were already saved
    svc.set_setting(SECTION, "history_1d", 10, "session", info.id)
    assert len(svc.bars(info.id, pid, Side.ANALYSIS, "ccy-eur").bars) < 60
    # a locked panel may still switch timeframe (a view choice), not draw
    svc.reveal(info.id, pid)
    svc.save_panel_state(info.id, pid, "ccy-eur", Side.ANALYSIS, {"interval": "4H"})
    with pytest.raises(NavigationError):
        svc.save_panel_state(info.id, pid, "ccy-eur", Side.ANALYSIS, {"drawings": []})


def test_calls_lock_and_table(tmp_path):
    svc = service(tmp_path)
    info = svc.create_session("cs", "currency_strength", PARAMS)
    pid = info.current_period_id
    assert svc.set_input(info.id, pid, "usd", "weak") == {"inputs": {"usd": "weak"}, "pages_changed": False}
    svc.set_input(info.id, pid, "eur", "strong")
    svc.set_input(info.id, pid, "eur", "")                                  # clicking again clears
    svc.set_input(info.id, pid, "jpy", "strong")
    with pytest.raises(ValueError):
        svc.set_input(info.id, pid, "jpy", "huge")
    with pytest.raises(KeyError):
        svc.set_input(info.id, pid, "xyz", "weak")
    table = svc.table(info.id, pid, Side.ANALYSIS, "calls")
    by_ccy = {r[0]: r for r in table.rows}
    assert by_ccy["USD"][1] == "Weak" and by_ccy["EUR"][1] == "—" and by_ccy["JPY"][1] == "Strong"
    assert sorted(r[3] for r in table.rows) == list(range(1, 9))
    svc.reveal(info.id, pid)
    with pytest.raises(NavigationError):
        svc.set_input(info.id, pid, "usd", "strong")
    reveal = svc.table(info.id, pid, Side.REVEAL, "calls")
    fits = {r[0]: r[4] for r in reveal.rows}
    assert fits["EUR"] == "—" and fits["USD"] in ("yes", "no")
    path = info.path
    svc.close_session(info.id)
    info = svc.open_session(path)
    assert svc.load_period(info.id, pid).inputs == {"usd": "weak", "jpy": "strong"}


def test_change_log(tmp_path):
    svc = service(tmp_path)
    info = svc.create_session("cs", "currency_strength", PARAMS)
    svc.set_setting(SECTION, "history_1h", 2, "session", info.id)
    svc.set_setting(SECTION, "history_1h", 2, "session", info.id)          # unchanged: not logged
    svc.reset_setting(SECTION, "history_1h", "session", info.id)
    svc.set_setting(SECTION, "history_4h", 8, "user", info.id)             # user scope: not this session's log
    svc.rename_session(info.id, "Renamed")
    svc.set_session_source(info.id, "synthetic")                            # same source: not logged
    path = info.path
    svc.close_session(info.id)
    info = svc.open_session(path)
    log = svc.session_log(info.id)
    assert [(e.kind, e.key, e.old, e.new) for e in log] == [
        ("name", "name", "cs", "Renamed"),
        ("setting", f"{SECTION}/history_1h", 2, None),
        ("setting", f"{SECTION}/history_1h", None, 2),
    ]


def _custom_lake(root: Path) -> Path:
    from fxt_journal.core.synthetic import SyntheticSource
    syn = SyntheticSource()
    for ccy in ("EUR", "USD"):
        for code, iv in (("1MIN", Interval.M15), ("1HOUR", Interval.H1)):     # 15M stands in for 1MIN here
            df = syn.bars(f"fxew8:{ccy}", iv, datetime(2023, 12, 1, tzinfo=UTC), datetime(2024, 2, 20, tzinfo=UTC))
            for year in (2023, 2024):
                part = df.filter(pl.col("time").dt.year() == year).select(
                    "time", mid_open="open", mid_high="high", mid_low="low", mid_close="close",
                    pairs=pl.lit(28, dtype=pl.UInt8), fit_rms_bp=pl.lit(0.5))
                path = (root / "custom/series=fxew8/source=dukascopy" / f"symbol={ccy}" / f"interval={code}"
                        / f"year={year}" / f"fxew8-{ccy}-{year}.parquet")
                path.parent.mkdir(parents=True, exist_ok=True)
                pq.write_table(part.to_arrow(), path)
    (root / "derived").mkdir(parents=True, exist_ok=True)
    return root


def test_lake_custom_series(tmp_path):
    root = _custom_lake(tmp_path / "lake")
    t = LakeType()
    native = t.open(t.Params(root=str(root), price="ask"), {})
    inv = native.inventory()
    assert inv["fxew8:EUR"][Interval.H1] == [2023, 2024]
    assert native.describe() == "series fxew8, 2023–2024"
    df = native.bars("fxew8:EUR", Interval.H1, datetime(2024, 1, 8, tzinfo=UTC), datetime(2024, 1, 9, tzinfo=UTC))
    assert df.height and df["close"][0] > 50                                # the index, mid only (price ignored)
    reg = SourceRegistry(types={"fxt-lake": LakeType})
    reg.add("Lake", "fxt-lake", {"root": str(root)})
    svc = service(sources=reg)
    cov = svc.coverage("lake", "currency_strength", {**PARAMS, "currencies": ["EUR", "USD", "JPY"]})
    assert cov == ["fxew8:JPY: not in this source"]


def test_drawings_remember_their_timeframe():
    svc = service()
    info = svc.create_session("cs", "currency_strength", PARAMS)
    pid = info.current_period_id
    d = {"id": "sr1", "kind": "hline", "points": [["2024-01-05T00:00:00Z", 104.5]], "tf": "1D"}
    svc.save_panel_state(info.id, pid, "ccy-eur", Side.ANALYSIS, {"drawings": [d], "interval": "1H"})
    state = svc.load_period(info.id, pid).row("ccy-eur").analysis.state
    assert state["interval"] == "1H" and state["drawings"][0]["tf"] == "1D"
    with pytest.raises(ValueError):
        svc.save_panel_state(info.id, pid, "ccy-eur", Side.ANALYSIS, {"drawings": [{**d, "tf": "2W"}]})
