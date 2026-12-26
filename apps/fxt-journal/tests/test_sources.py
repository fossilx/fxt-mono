"""Data sources (spec 31): resampling, the fxt lake type, instances, secrets, sessions."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fxt_journal.app.service import JournalService
from fxt_journal.app.store import SCHEMA_VERSION, SqliteStore
from fxt_journal.core.data import DataView, Interval
from fxt_journal.core.model import Side
from fxt_journal.core.periods import forex_week
from fxt_journal.core.synthetic import SyntheticSource
from fxt_journal.sources import SecretStore, SourceAdapter, SourceError, SourceRegistry
from fxt_journal.sources.adapter import base_interval
from fxt_journal.sources.lake import LakeType

UTC = timezone.utc
SYN = SyntheticSource()


# --------------------------------------------------------------------------- a small fake lake

def _minute_rows(bars15: pl.DataFrame) -> pl.DataFrame:
    """1-minute bars whose 15M aggregate is exactly the given 15M bars."""
    rows = []
    for t, _, o, h, l, c, v in bars15.iter_rows():
        for k in range(15):
            px = {0: o, 5: h, 10: l, 14: c}.get(k, (o + c) / 2)
            rows.append((t + timedelta(minutes=k), o if k == 0 else px, max(px, o if k == 0 else px), px, px, v / 15))
    df = pl.DataFrame(rows, schema=["time", "open", "high", "low", "close", "v"], orient="row")
    return df.with_columns(pl.col("open").alias("mo"))


def _bar_core(df: pl.DataFrame) -> pl.DataFrame:
    """BAR_CORE columns from simple OHLC: bid = mid - 0.0001, ask = mid + 0.0001."""
    cols = {"time": pl.col("time").cast(pl.Datetime("us", "UTC"))}
    for side, off in (("bid", -0.0001), ("ask", 0.0001), ("mid", 0.0)):
        for f in ("open", "high", "low", "close"):
            cols[f"{side}_{f}"] = pl.col(f) + off
    return df.select(**cols, bid_volume=pl.col("v"), ask_volume=pl.col("v"),
                     tick_count=pl.lit(10, dtype=pl.UInt32), spread_mean=pl.lit(0.0002),
                     spread_min=pl.lit(0.0002), spread_max=pl.lit(0.0002))


def _write(path: Path, df: pl.DataFrame, failed: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"checks": [{"name": "x", "status": "fail" if failed else "pass"}], "dataset": {"symbol": "X"}}
    table = df.to_arrow().replace_schema_metadata({"fxt-data:type": "BarsMeta@1", "fxt-data:json": json.dumps(meta)})
    pq.write_table(table, path)


def make_lake(root: Path, symbol: str = "EURUSD", start=datetime(2023, 12, 18, tzinfo=UTC),
              end=datetime(2024, 1, 20, tzinfo=UTC), failed_years: tuple[int, ...] = ()) -> Path:
    b15 = SYN.bars(symbol, Interval.M15, start, end)
    m1 = _minute_rows(b15)
    h1 = (m1.sort("time").group_by_dynamic("time", every="1h")
          .agg(pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last(), pl.col("v").sum()))
    for code, df in (("1MIN", m1), ("1HOUR", h1)):
        core = _bar_core(df)
        for year in sorted(set(core["time"].dt.year().to_list())):
            part = core.filter(pl.col("time").dt.year() == year)
            path = (root / "derived" / "source=dukascopy" / "market=forex" / f"symbol={symbol}" / f"interval={code}"
                    / f"year={year}" / f"{symbol}-{year}.parquet")
            _write(path, part, failed=year in failed_years)
    return root


@pytest.fixture(scope="module")
def lake(tmp_path_factory) -> Path:
    return make_lake(tmp_path_factory.mktemp("lake") / "lake")


def lake_source(root: Path, **params) -> SourceAdapter:
    t = LakeType()
    return SourceAdapter(t.open(t.Params(root=str(root), **params), {}), name="test lake")


# --------------------------------------------------------------------------- resampling

def test_base_interval_choice():
    lake_native = frozenset({Interval.M1, Interval.H1})
    assert base_interval(Interval.M15, lake_native) is Interval.M1
    assert base_interval(Interval.H4, lake_native) is Interval.H1
    assert base_interval(Interval.D1, lake_native) is Interval.H1
    assert base_interval(Interval.D1, frozenset({Interval.H4})) is None      # 4H buckets don't fit 17:00 NY


class _Native15:
    native = frozenset({Interval.M15})

    def bars(self, s, i, a, b, seed=None):
        return SYN.bars(s, i, a, b, seed=seed)

    def inventory(self):
        return None


@pytest.mark.parametrize("interval", [Interval.H1, Interval.H4, Interval.D1])
def test_adapter_matches_synthetic_aggregation(interval):
    """Built from 15M, coarser bars equal the synthetic source's own (times, ends, OHLC) across DST."""
    a, b = datetime(2024, 3, 4, tzinfo=UTC), datetime(2024, 3, 30, tzinfo=UTC)
    got = SourceAdapter(_Native15()).bars("EURUSD", interval, a, b)
    want = SYN.bars("EURUSD", interval, a, b)
    assert got["time"].to_list() == want["time"].to_list()
    assert got["end"].to_list() == want["end"].to_list()
    for c in ("open", "high", "low", "close"):
        assert got[c].to_list() == pytest.approx(want[c].to_list())


def test_unfinished_bucket_hidden_at_limit():
    ad = SourceAdapter(_Native15())
    a = datetime(2024, 3, 4, tzinfo=UTC)
    limit = datetime(2024, 3, 6, 14, 30, tzinfo=UTC)
    df = DataView(ad, limit).bars("EURUSD", Interval.H4, a, limit)
    assert df["end"].max() <= limit
    assert df["time"].max() == datetime(2024, 3, 6, 8, tzinfo=UTC)         # the 12:00 bucket is still open
    daily = DataView(ad, limit).bars("EURUSD", Interval.D1, a, limit)
    assert daily["end"].max() <= limit


def test_friday_close_ends_last_bucket(lake):
    """At a Friday-close cutoff, the week's last 4H bar is visible (ends at the close, not 00:00)."""
    week = forex_week(date(2024, 1, 8))
    df = DataView(lake_source(lake), week.end).bars("EURUSD", Interval.H4, week.start, week.end)
    assert df["end"].max() == week.end
    assert df["time"].max() == datetime(2024, 1, 12, 20, tzinfo=UTC)


# --------------------------------------------------------------------------- the lake type

def test_lake_inventory_and_bars(lake):
    src = lake_source(lake)
    inv = src.native_source.inventory()
    assert inv == {"EURUSD": {Interval.M1: [2023, 2024], Interval.H1: [2023, 2024]}}
    assert src.native_source.native == frozenset({Interval.M1, Interval.H1})
    a, b = datetime(2023, 12, 27, tzinfo=UTC), datetime(2024, 1, 5, tzinfo=UTC)      # across the year boundary
    m15 = src.bars("EURUSD", Interval.M15, a, b)
    want = SYN.bars("EURUSD", Interval.M15, a, b)
    assert m15["time"].to_list() == want["time"].to_list()
    assert m15["close"].to_list() == pytest.approx(want["close"].to_list())
    h1 = src.bars("EURUSD", Interval.H1, a, b)
    assert h1.height and h1["time"].dt.year().unique().sort().to_list() == [2023, 2024]
    assert (h1["end"] - h1["time"]).unique().to_list() == [timedelta(hours=1)]


def test_lake_price_side(lake):
    a, b = datetime(2024, 1, 8, tzinfo=UTC), datetime(2024, 1, 9, tzinfo=UTC)
    mid = lake_source(lake).bars("EURUSD", Interval.H1, a, b)
    ask = lake_source(lake, price="ask").bars("EURUSD", Interval.H1, a, b)
    assert (ask["close"] - mid["close"]).to_list() == pytest.approx([0.0001] * mid.height)


def test_lake_errors(tmp_path, lake):
    t = LakeType()
    with pytest.raises(SourceError, match="not an fxt lake root"):
        t.open(t.Params(root=str(tmp_path)), {})
    with pytest.raises(SourceError, match="Set the lake root"):
        t.open(t.Params(root=""), {})
    src = lake_source(lake)
    with pytest.raises(SourceError, match="no GBPUSD"):
        src.bars("GBPUSD", Interval.H1, datetime(2024, 1, 8, tzinfo=UTC), datetime(2024, 1, 9, tzinfo=UTC))
    # years outside the lake: empty, not an error
    assert src.bars("EURUSD", Interval.H1, datetime(2020, 1, 6, tzinfo=UTC), datetime(2020, 1, 7, tzinfo=UTC)).height == 0


def test_lake_skip_failed(tmp_path):
    root = make_lake(tmp_path / "lake", failed_years=(2023,))
    src = lake_source(root, skip_failed=True)
    assert src.native_source.inventory()["EURUSD"][Interval.H1] == [2024]
    assert "failed their checks" in src.native_source.check()[0]
    assert lake_source(root).native_source.inventory()["EURUSD"][Interval.H1] == [2023, 2024]


# --------------------------------------------------------------------------- instances & secrets

def _registry(**kw) -> SourceRegistry:
    from pydantic import BaseModel, Field

    from fxt_journal.sources import SourceType

    class Params(BaseModel):
        account: str = ""
        password: str = Field("", json_schema_extra={"secret": True})

    class Api(SourceType):
        id = "api"
        name = "Some API"
        cacheable = False

        def open(self, params, secrets):
            if params.password != "hunter2":
                raise SourceError("login failed")
            return _Native15()

    Api.Params = Params
    return SourceRegistry(types={"fxt-lake": LakeType, "api": Api}, secrets=SecretStore(backend="memory"), **kw)


def test_registry_instances_and_secrets(lake):
    saved = {}
    reg = _registry(persist=lambda inst, default: saved.update(inst=inst, default=default))
    a = reg.add("Main lake", "fxt-lake", {"root": str(lake)})
    b = reg.add("Main lake", "fxt-lake", {"root": str(lake), "price": "bid"})
    assert (a.slug, b.slug) == ("main-lake", "main-lake-2")
    api = reg.add("Broker", "api", {"account": "me"}, {"password": "hunter2"})
    assert "password" not in api.params and reg.secrets.get("broker", "password") == "hunter2"
    assert [i.slug for i in saved["inst"]] == ["main-lake", "main-lake-2", "broker"]
    assert reg.source("broker").bars("EURUSD", Interval.H1, datetime(2024, 1, 8, tzinfo=UTC),
                                     datetime(2024, 1, 9, tzinfo=UTC)).height
    # updating without the secret keeps it; a wrong one fails on open
    reg.update("broker", "Broker", {"account": "me2"})
    assert reg.secrets.get("broker", "password") == "hunter2"
    reg.update("broker", "Broker", {"account": "me2"}, {"password": "nope"})
    with pytest.raises(SourceError, match="login failed"):
        reg.source("broker")
    assert reg.test("api", {"account": "x"}, {"password": "hunter2"})["ok"]
    assert reg.test("fxt-lake", {"root": str(lake)})["summary"] == "1 symbols, 2023–2024"
    reg.set_default("main-lake-2")
    reg.delete("main-lake-2")
    assert reg.default == "synthetic" and reg.secrets.get("broker", "password") == "nope"
    reg.delete("broker")
    assert reg.secrets.get("broker", "password") == ""
    with pytest.raises(ValueError):
        reg.delete("synthetic")


def test_secret_file_fallback(tmp_path):
    store = SecretStore(fallback=tmp_path / "secrets.json", backend="file")
    store.set("x", "password", "s3cret")
    assert store.get("x", "password") == "s3cret"
    assert (tmp_path / "secrets.json").stat().st_mode & 0o077 == 0
    store.set("x", "password", "")
    assert store.get("x", "password") == ""


# --------------------------------------------------------------------------- sessions

PARAMS = {"symbol": "EURUSD", "bar_interval": "4H", "lookback_weeks": 1,
          "first_week": "2024-01-08", "last_week": "2024-01-08", "data_seed": 1}


def test_session_uses_its_source(tmp_path, lake):
    reg = _registry()
    reg.add("Lake", "fxt-lake", {"root": str(lake)})
    svc = JournalService(store=SqliteStore(tmp_path / "s"), sources=reg)
    info = svc.create_session("lake run", "weekly_random", PARAMS, source="lake")
    assert info.source_slug == "lake" and info.source_problem is None
    view = svc.load_period(info.id, info.current_period_id)
    bars = svc.bars(info.id, view.id, Side.ANALYSIS, "main")
    assert bars.bars                                     # lake data, no seed involved
    path = info.path
    svc.close_session(info.id)
    meta = dict(sqlite3.connect(path).execute("SELECT key, value FROM meta").fetchall())
    assert json.loads(meta["source"])["slug"] == "lake" and json.loads(meta["schema_version"]) == SCHEMA_VERSION

    # the instance changes: a warning listing the change; accepting records the new snapshot
    reg.update("lake", "Lake", {"root": str(lake), "price": "bid"})
    info = svc.open_session(path)
    assert info.source_problem.level == "warning" and info.source_problem.changes == ["price: mid → bid"]
    info = svc.set_session_source(info.id, "lake")
    assert info.source_problem is None
    svc.close_session(info.id)

    # the instance is gone: an error, data calls fail readably, choosing another fixes it
    reg.delete("lake")
    info = svc.open_session(path)
    assert info.source_problem.level == "error"
    with pytest.raises(SourceError, match="No data"):
        svc.bars(info.id, info.current_period_id, Side.ANALYSIS, "main")
    info = svc.set_session_source(info.id, "synthetic")
    assert info.source_problem is None


def test_old_sessions_are_synthetic(tmp_path):
    svc = JournalService(SyntheticSource(), SqliteStore(tmp_path))
    info = svc.create_session("old", "weekly_random", PARAMS)
    path = info.path
    svc.close_session(info.id)
    conn = sqlite3.connect(path)
    conn.execute("DELETE FROM meta WHERE key = 'source'")
    conn.execute("UPDATE meta SET value = '4' WHERE key = 'schema_version'")
    conn.commit()
    conn.close()
    info = svc.open_session(path)
    assert info.source_slug == "synthetic" and info.source_problem is None


def test_coverage(tmp_path, lake):
    reg = _registry()
    reg.add("Lake", "fxt-lake", {"root": str(lake)})
    svc = JournalService(sources=reg)
    assert svc.coverage("lake", "weekly_random", PARAMS) == []
    early = {**PARAMS, "first_week": "2023-01-09", "last_week": "2023-01-09"}      # daily chart: 52 weeks back
    assert svc.coverage("lake", "weekly_random", early) == ["EURUSD 1H: no data for 2022"]
    gbp = svc.coverage("lake", "weekly_random", {**PARAMS, "symbol": "GBPUSD"})
    assert gbp == ["GBPUSD: not in this source"]
    assert svc.coverage("synthetic", "weekly_random", PARAMS) == []


def test_plugins_provide_source_types(tmp_path):
    from fxt_journal.plugins.bundled import CoreSources
    from fxt_journal.plugins.manager import PluginManager
    from fxt_journal.sources.api import SOURCE_TYPES
    (tmp_path / "my_api.py").write_text(
        "from pydantic import BaseModel\n"
        "from fxt_journal.plugins.api import Plugin, SourceType\n"
        "class MyApi(SourceType):\n"
        "    id = 'my-api'\n    name = 'My API'\n"
        "    class Params(BaseModel):\n        account: str = ''\n"
        "class P(Plugin):\n    id = 'my-api-plugin'\n    name = 'My API'\n"
        "    def source_types(self):\n        return [MyApi]\n"
        "plugin = P()\n")
    mgr = PluginManager(folder=tmp_path, bundled=[CoreSources()], use_entry_points=False).load()
    assert mgr.status["my-api-plugin"].source_types == ["my-api"]
    assert mgr.status["core-sources"].source_types == ["fxt-lake"]
    assert {"my-api", "fxt-lake"} <= set(SOURCE_TYPES)
    svc = JournalService(sources=SourceRegistry())
    assert {t["id"] for t in svc.source_types()} >= {"my-api", "fxt-lake"}
    lake_fields = next(t for t in svc.source_types() if t["id"] == "fxt-lake")["fields"]
    assert next(f for f in lake_fields if f["key"] == "root")["browse"] == "folder"
    SOURCE_TYPES.pop("my-api")
