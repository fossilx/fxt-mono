import json

import numpy as np
import polars as pl
import pytest

from conftest import LAKE_START
from fxtreplay.sources import SourceConfig, SourceError, Sources, TickData, TradePrices

START = int(LAKE_START.timestamp())
DAY = 86_400
FAR = 4_000_000_000


@pytest.fixture
def sources(tmp_path, monkeypatch):
    monkeypatch.delenv("FXTLAKE_DATA", raising=False)
    return Sources(tmp_path / "sources.json")


def lake(sources, root, **params):
    return sources.open(SourceConfig(id="x", name="Lake", type="fxt-lake", params={"root": str(root), **params}))


def test_lake_symbols(sources, lake_root):
    found = {s.symbol: s for s in lake(sources, lake_root).symbols()}
    assert list(found) == ["EURUSD", "USDJPY"]
    assert (found["USDJPY"].base, found["USDJPY"].quote, found["USDJPY"].digits) == ("USD", "JPY", 3)
    assert found["EURUSD"].digits == 5 and found["EURUSD"].years == (2024, 2025)


def test_lake_bars_match_its_ticks(sources, lake_root):
    source = lake(sources, lake_root)
    q = source.quotes("EURUSD", 0, FAR)
    assert len(q) > 5000 and (np.diff(q.time) > 0).all() and q.time[0] < START + DAY * 2 < q.time[-1]
    for n in (0, 3000, len(q) - 1):
        ticks = source.ticks("EURUSD", int(q.time[n]) * 1000, int(q.time[n] + 60) * 1000)
        bids, asks = [t.bid for t in ticks], [t.ask for t in ticks]
        assert [p[n] for p in q.bid] == pytest.approx([bids[0], max(bids), min(bids), bids[-1]])
        assert [p[n] for p in q.ask] == pytest.approx([asks[0], max(asks), min(asks), asks[-1]])
        assert ticks[0].time // 60_000 == q.time[n] // 60


def test_ranges_include_the_start_and_not_the_end(sources, lake_root):
    source = lake(sources, lake_root)
    t = source.quotes("EURUSD", 0, FAR).time
    for part in (source.quotes("EURUSD", int(t[10]), int(t[20])), source.candles("EURUSD", int(t[10]), int(t[20]))):
        assert part.time.tolist() == t[10:20].tolist()
    assert len(source.candles("EURUSD", 0, 60)) == len(source.quotes("EURUSD", 0, 60)) == 0


@pytest.mark.parametrize("type", ["fxt-lake", "synthetic"])
def test_candles_can_be_mid_bid_or_ask(sources, lake_root, type):
    def opened(price):
        root = {"root": str(lake_root)} if type == "fxt-lake" else {}
        return sources.open(SourceConfig(id="x", name="x", type=type, params={"price": price, **root}))
    q = opened("mid").quotes("EURUSD", 0, FAR)
    close = {p: opened(p).candles("EURUSD", 0, FAR).close for p in ("bid", "mid", "ask")}
    assert np.allclose(close["bid"], q.bid.close) and np.allclose(close["ask"], q.ask.close)
    assert np.allclose(close["mid"], (q.bid.close + q.ask.close) / 2)


def test_ticks_can_be_missing_or_turned_off(sources, lake_root):
    minute = (START * 1000, START * 1000 + 60_000)
    assert lake(sources, lake_root).ticks("EURUSD", *minute)
    assert lake(sources, lake_root, use_ticks=False).ticks("EURUSD", *minute) is None
    assert lake(sources, lake_root).ticks("EURUSD", 0, 60_000) is None              # a year without ticks


def test_lake_problems_are_explained(sources, lake_root, tmp_path):
    with pytest.raises(SourceError, match="Choose the lake's folder"):
        sources.open(SourceConfig(id="x", name="x", type="fxt-lake"))
    with pytest.raises(SourceError, match="isn't an fxt lake"):
        lake(sources, tmp_path)
    with pytest.raises(SourceError, match="no 1HOUR bars"):
        lake(sources, lake_root, interval="1HOUR")
    with pytest.raises(SourceError, match="interval"):
        lake(sources, lake_root, interval="2MIN")


def test_unreadable_file(sources, tmp_path):
    folder = tmp_path / "lake/derived/source=dukascopy/market=forex/symbol=EURUSD/interval=1MIN/year=2024"
    folder.mkdir(parents=True)
    pl.DataFrame({"wrong": [1]}).write_parquet(folder / "EURUSD-2024.parquet")
    with pytest.raises(SourceError, match="can't be read"):
        lake(sources, tmp_path / "lake").quotes("EURUSD", START, START + DAY)


def test_synthetic_spread(sources):
    source = sources.open(SourceConfig(id="x", name="x", type="synthetic", params={"spread": 2}))
    for symbol, spread in (("EURUSD", 0.0002), ("USDJPY", 0.02)):
        q = source.quotes(symbol, 0, FAR)
        assert np.allclose(q.ask.high - q.bid.high, spread)
    assert isinstance(source, TradePrices) and not isinstance(source, TickData)


def test_first_run_finds_the_lake(tmp_path, monkeypatch, lake_root):
    monkeypatch.setenv("FXTLAKE_DATA", str(lake_root.parent))
    sources = Sources(tmp_path / "sources.json")
    assert [(c.id, c.name, sources.origin(c)) for c in sources.configs] == [
        ("lake", "fxt:lake", "local"), ("made-up", "fxt:synthetic", "local")]
    assert sources.open(sources.get("lake")).symbols()


def test_old_names_are_replaced(tmp_path):
    path = tmp_path / "sources.json"
    path.write_text(json.dumps([
        {"id": "lake", "name": "My lake", "type": "fxt-lake"}, {"id": "made-up", "name": "Made-up prices", "type": "synthetic"},
        {"id": "dukascopy", "name": "Dukascopy", "type": "dukascopy"}, {"id": "own", "name": "Mine", "type": "dukascopy"},
        {"id": "gone", "name": "Gone", "type": "gone"}]))
    sources = Sources(path)
    assert [(c.name, sources.origin(c)) for c in sources.configs] == [
        ("fxt:lake", "local"), ("fxt:synthetic", "local"), ("dukascopy-python", "web"), ("Mine", "web"), ("Gone", "")]


def test_the_list_is_saved(sources):
    a = sources.add("My Lake", "synthetic", {"spread": 1.0, "price": "bid"})
    assert (a.id, a.params) == ("my-lake", {"price": "bid"})
    assert sources.add("My lake", "synthetic", {}).id == "my-lake-2"
    sources.update("my-lake", "Renamed", {"spread": 3})
    sources.remove("my-lake-2")
    again = Sources(sources.path)
    assert [(c.id, c.name, c.params) for c in again.configs] == [
        ("made-up", "fxt:synthetic", {}), ("my-lake", "Renamed", {"spread": 3.0})]
    with pytest.raises(SourceError, match="plugin missing"):
        sources.add("x", "nope", {})


def test_a_broken_list_is_kept(sources):
    sources.path.write_text("{ not json")
    again = Sources(sources.path)
    assert again.configs == [] and "sources.broken.json" in again.warning
    assert (sources.path.parent / "sources.broken.json").read_text() == "{ not json"


def test_changed_and_missing_sources(sources):
    saved = sources.add("A", "synthetic", {})
    assert sources.problem(saved) is None
    sources.update("a", "Just renamed", {})
    assert sources.problem(saved) is None
    sources.update("a", "A", {"spread": 5})
    assert sources.problem(saved) == "changed"
    sources.remove("a")
    assert sources.problem(saved) == "missing"
