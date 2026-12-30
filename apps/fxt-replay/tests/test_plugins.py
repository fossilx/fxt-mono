"""Plugins, sources that download, and sessions that use several sources."""

import json
import os
import shutil
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from fxtcharts.indicators import catalog, run
from fxtcharts.indicators.checks import _sample
from fxtreplay.app import ReplayApp
from fxtreplay.plugins import PluginError, load_plugins
from fxtreplay.sources import Cancelled, SourceError, Wanted
from fxtreplay.trading import Side, TradingError

DAY = 86_400
quiet = lambda done, text: None


def ts(*args):
    return int(datetime(*args, tzinfo=UTC).timestamp())


@pytest.fixture
def app(tmp_path, toy, monkeypatch):
    monkeypatch.delenv("FXTLAKE_DATA", raising=False)
    a = ReplayApp(tmp_path / "config", tmp_path / "data")
    a.sources.add("Indices", "toy", {})
    return a


def form(**changes):
    return {"name": "Mixed", "source": "made-up", "start": "2025-03-03", "end": "2025-03-28", "history_days": 300,
            "rows": 1, "cols": 2, "charts": [{"symbol": "made-up:EURUSD", "timeframe": "60"},
                                             {"symbol": "indices:^SPX", "timeframe": "1D"}],
            "symbols": ["indices:^VIX"], "account": {"balance": 5000}, **changes}


# ---------------------------------------------------------------- plugins

def test_own_sources_are_plugins():
    assert [(p.plugin.id, p.problem) for p in load_plugins()] == [
        ("fxt-lake", None), ("synthetic", None), ("dukascopy", None)]


def test_a_bad_plugin_is_left_out_with_a_reason(tmp_path):
    good = "from fxtreplay.plugins import Plugin\nclass P(Plugin):\n    id, name = '{0}', 'My {0}'\nplugin = P()\n"
    for name, text in {"a": good.format("one"), "b": good.format("one"), "c": "import nope_not_here", "d": "1 / 0",
                       "e": "x = 1", "f": good.format("two").replace("id,", "api = 99\n    id,"), "_skip": "1 / 0"}.items():
        (tmp_path / f"{name}.py").write_text(text)
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder/__init__.py").write_text("from .part import plugin")
    (tmp_path / "folder/part.py").write_text(good.format("three"))
    found = {os.path.basename(p.where): p for p in load_plugins(tmp_path)[3:]}
    assert found["a.py"].plugin.id == "one" and found["folder"].plugin.id == "three"
    assert "already" in found["b.py"].problem and "'nope_not_here'" in found["c.py"].problem
    assert "ZeroDivisionError" in found["d.py"].problem and "plugin = " in found["e.py"].problem
    assert "version 99" in found["f.py"].problem and "_skip.py" not in found


INDICATOR = """
import numpy as np
from fxtcharts.indicators import Indicator, Plot
class {name}(Indicator):
    id, title, short = "{id}", "{name}", "{name}"
    plots = (Plot("a", "A", "#ffffff"),)
    @staticmethod
    def compute(bars, p):
        {body}
"""


def indicator(folder, name="Mine", body="return {'a': bars.close * 2}", id="mine"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name.lower()}.py").write_text(INDICATOR.format(name=name, id=id, body=body))


def ids():
    return {i["id"] for i in catalog() if i["added"]}


def test_indicator_plugins(tmp_path):
    folder = tmp_path / "config/plugins"
    indicator(folder)
    app = ReplayApp(tmp_path / "config", tmp_path / "data")
    assert ids() == {"mine"}
    indicator(folder, body="return {'a': bars.close * 3}")          # the same length, within the same second
    app.reload_plugins()
    bars = _sample()
    assert np.allclose(run("mine", {}, bars)["a"], bars.close * 3)
    indicator(folder, body="return {'a': bars.close / nothing}")
    app.reload_plugins()
    problem = app.sources.plugins[-1].problem
    assert "Mine: NameError" in problem and "(mine.py, line 9)" in problem
    assert np.allclose(run("mine", {}, bars)["a"], bars.close * 3)  # the last version that worked
    app.reload_plugins()
    assert ids() == {"mine"}                                        # still
    (folder / "mine.py").unlink()
    app.reload_plugins()
    assert ids() == set() and not list(folder.iterdir())            # and no compiled copies left there


@pytest.mark.parametrize("body, problem", [
    ("return {'b': bars.close}", "nothing for the plot 'a'"),
    ("return bars.close", "dict"),
    ("return {'a': bars.close[1:]}", "one value per bar"),
    ("return {'a': ['x'] * len(bars)}", "aren't all numbers"),
    ("return {'a': np.append(bars.close[1:], np.nan)}", "looks ahead"),
    ("return {'a': bars.close / bars.close.max(initial=1)}", "looks ahead"),
    ("return {'a': np.full(len(bars), bars.close[0])}", "IndexError"),       # no bars yet
    ("return {'a': = 1}", "Line 9 of mine.py isn't valid Python"),
])
def test_mistakes_in_an_indicator(tmp_path, body, problem):
    indicator(tmp_path, body=body)
    p = load_plugins(tmp_path)[-1]
    assert p.plugin is None and problem in p.problem


def test_a_source_type_can_say_where_its_prices_come_from(tmp_path):
    text = Path(__file__).with_name("toy_plugin.py").read_text()
    for name, origin in (("one", "web"), ("two", "moon")):
        changed = text.replace('id = "toy"', f'id = "{name}"').replace('    name = "Toy"\n\n    def open', f'    name = "Toy"\n    origin = "{origin}"\n\n    def open')
        (tmp_path / f"{name}.py").write_text(changed)
    one, two = load_plugins(tmp_path)[3:]
    assert one.problem is None and one.source_types[0].origin == "web"
    assert "origin of 'Toy'" in two.problem


def test_indicator_ids_are_unique(tmp_path):
    indicator(tmp_path, "A", id="sma")
    indicator(tmp_path, "B")
    indicator(tmp_path, "C")
    a, b, c = load_plugins(tmp_path)[3:]
    assert "'sma'" in a.problem and b.problem is None and "'mine'" in c.problem


def test_new_indicator_from_the_example(tmp_path):
    app = ReplayApp(tmp_path / "config", tmp_path / "data")
    first, second = app.new_indicator('My "best" one'), app.new_indicator('My "best" one')
    app.reload_plugins()
    assert (first.name, second.name) == ("my_best_one.py", "my_best_one_2.py")
    assert ids() == {"my-best-one", "my-best-one-2"} and not [p for p in app.sources.plugins if p.problem]
    with pytest.raises(PluginError):
        app.new_indicator(" ")


# ---------------------------------------------------------------- downloading

def test_files_are_shared_and_complete_years(app, toy):
    source = app.sources.open(app.sources.get("indices"))
    seen = []
    source.prepare([Wanted("^SPX", ts(2023, 5, 1), ts(2024, 2, 1))], lambda done, text: seen.append((done, text)))
    assert sorted(toy()) == [f"^SPX {ts(2023, 1, 1)}", f"^SPX {ts(2024, 1, 1)}"]
    assert seen[0][0] == 0 and seen[-1][0] == 1 and [d for d, _ in seen] == sorted(d for d, _ in seen)
    source.prepare([Wanted("^SPX", ts(2024, 3, 1), ts(2024, 9, 1))], quiet)     # there already
    assert len(toy()) == 2
    bars = source.candles("^SPX", ts(2023, 12, 27), ts(2024, 1, 4))
    assert [datetime.fromtimestamp(t, UTC).day for t in bars.time] == [27, 28, 29, 1, 2, 3]
    assert len(source.candles("^VIX", ts(2023, 1, 1), ts(2024, 1, 1))) == 0
    assert np.allclose(source.quotes("^SPX", 0, ts(2030, 1, 1)).bid.close, source.candles("^SPX", 0, ts(2030, 1, 1)).close)


def test_a_year_that_was_not_over_is_fetched_again(app, toy):
    source = app.sources.open(app.sources.get("indices"))
    want = [Wanted("^SPX", ts(2024, 2, 1), ts(2024, 6, 1))]
    source.prepare(want, quiet)
    file, = source.folder.rglob("*.npz")
    os.utime(file, (ts(2024, 7, 1),) * 2)                        # after what is wanted: enough
    source.prepare(want, quiet)
    assert len(toy()) == 1
    os.utime(file, (ts(2024, 5, 1),) * 2)
    source.prepare(want, quiet)
    assert len(toy()) == 2


def test_stopping_and_failing(app, toy, monkeypatch):
    source = app.sources.open(app.sources.get("indices"))
    want = [Wanted("^SPX", ts(2010, 1, 1), ts(2024, 1, 1))]
    monkeypatch.setenv("TOY_WAIT", "0.3")

    def stop(done, text):
        if done > 0:
            raise Cancelled
    began = time.monotonic()
    with pytest.raises(Cancelled):
        source.prepare(want, stop)
    assert time.monotonic() - began < 2 and 1 <= len(toy()) <= 4
    time.sleep(0.5)
    here = len(toy())
    monkeypatch.setenv("TOY_WAIT", "0")
    source.prepare(want, quiet)
    assert len(toy()) == 14 and here < 14                       # what was there is kept
    assert not list(source.folder.rglob("*.tmp"))
    monkeypatch.setenv("TOY_FAILS", "1")
    with pytest.raises(SourceError, match="couldn't download .VIX for 2020.*no network"):
        source.prepare([Wanted("^VIX", ts(2020, 1, 1), ts(2020, 3, 1))], quiet)


def test_a_damaged_file_is_explained(app):
    source = app.sources.open(app.sources.get("indices"))
    source.prepare([Wanted("^SPX", ts(2024, 2, 1), ts(2024, 6, 1))], quiet)
    next(source.folder.rglob("*.npz")).write_bytes(b"nonsense")
    with pytest.raises(SourceError, match="Delete it"):
        source.candles("^SPX", ts(2024, 2, 1), ts(2024, 6, 1))


# ---------------------------------------------------------------- sessions with several sources

def opened(app, slug, **kw):
    problems = app.prepare(app.to_open(slug), quiet)
    return app.open(slug, **kw), problems


def test_a_session_with_a_reference(app, toy):
    slug = app.create(form())
    spec = app.to_open(slug)
    assert [(u.source.id, u.symbols) for u in spec.uses] == [("made-up", None), ("indices", ["^SPX", "^VIX"])]
    assert app.downloads(spec) and toy() == []                  # creating doesn't wait for a download
    s, problems = opened(app, slug)
    assert problems == [] and s.warning is None and len(toy()) == 4        # two years of two symbols
    feed = s.feed
    assert feed.timeframes_of("indices:^SPX") == ["1D", "1W", "1M"] and "1" in feed.steps
    for _ in range(60):                                         # a day never shows before it is over
        feed.step("60")
        assert feed.bars("indices:^SPX", "1D", limit=1).time[-1] + DAY <= feed.cursor
    with pytest.raises(TradingError, match="^.SPX is for reference only"):
        with s.trading("indices:^SPX"):
            pass
    with s.trading("made-up:EURUSD") as e:
        assert "indices:^SPX" not in e.instruments
        t = e.open_trade("made-up:EURUSD", Side.BUY, 1000)
    assert t.symbol == "made-up:EURUSD" and s.file.events()[0].new["symbol"] == "made-up:EURUSD"
    s.close()


def test_a_reference_that_fails_leaves_the_rest(app, toy, monkeypatch):
    slug = app.create(form())
    monkeypatch.setenv("TOY_FAILS", "1")
    s, problems = opened(app, slug)
    assert "no network" in problems[0] and "no ^SPX prices" in s.warning
    assert len(s.feed.bars("indices:^SPX", "1D")) == 0 and len(s.feed.bars("made-up:EURUSD", "60")) > 100
    s.feed.step("60")
    s.close()
    app.sources.types.pop("toy")                                # and without the plugin
    assert not app.downloads(app.to_open(slug))
    s, problems = opened(app, slug)
    assert "plugin missing" in problems[0] and "Indices can't be opened" in s.warning
    assert "indices:^SPX" in s.feed.instruments
    s.close()


def test_changing_the_reference_symbols(app):
    slug = app.create(form())
    p = app.picked(app.to_open(slug))
    assert (p["trading"], p["downloads"], [x["id"] for x in p["symbols"]]) == (
        "made-up", False, ["indices:^SPX", "indices:^VIX"])
    app.change_symbols(slug, ["indices:^VIX"])
    spec = app.to_open(slug)
    assert spec.references[0].symbols == ["^VIX"] and [c.symbol for c in spec.charts] == ["made-up:EURUSD"] * 2
    app.change_symbols(slug, [])
    assert app.to_open(slug).references == []
    opened(app, slug)[0].close()


def test_search(app):
    app.sources.add("No folder", "fxt-lake", {})
    found = app.search("volat")
    assert [s["id"] for s in found["symbols"]] == ["indices:^VIX"] and "No folder" in found["problems"][0]
    assert app.search("usd")["symbols"][0]["symbol"].startswith("USD")
    assert app.search("usd", skip="made-up")["symbols"] == [] == app.search(" ")["symbols"]
    with pytest.raises(SourceError, match="nothing that can be traded"):
        app.choices("indices")


# ---------------------------------------------------------------- Dukascopy, with a made-up answer

@pytest.fixture
def dukascopy(app, monkeypatch):
    from fxtreplay.sources import dukascopy as d
    asked = []

    def fetch(code, count, unit, side, start, end, **_):
        asked.append((code, side, start))
        out = []
        at, last = int(start.timestamp()), int(end.timestamp())
        for n, t in enumerate(range(at, last, 3600 * count)):
            closed = datetime.fromtimestamp(t, UTC).weekday() == 5
            p = 1.08 + (0.0002 if side is d.OfferSide.ASK else 0)
            out.append(d.dukascopy.Candle(datetime.fromtimestamp(t, UTC), p, p + 0.001, p - 0.001, p, 0 if closed else 5, unit, count))
        return out
    monkeypatch.setattr(d.dukascopy, "fetch_candles", fetch)
    app.sources.add("Duka", "dukascopy", {})
    return asked


def test_dukascopy_symbols(app, dukascopy):
    symbols = {s.symbol: s for s in app.sources.open(app.sources.get("duka")).symbols()}
    e, i = symbols["EURUSD"], symbols["USA500.IDX/USD"]
    assert (e.base, e.quote, e.digits, e.tradable, e.resolution) == ("EUR", "USD", 5, True, 3600)
    assert symbols["USDJPY"].digits == 3 and i.kind == "index" and not i.tradable
    gold, copper = symbols["XAU/USD"], symbols["COPPER.CMD/USD"]
    assert (gold.base, gold.quote, gold.tradable, gold.market) == ("XAU", "USD", True, "metals") and not copper.tradable
    assert symbols["XPT.CMD/USD"].base == "XPT" and not symbols["XAU/XAG"].tradable
    assert app.search("dollar index")["symbols"][0]["symbol"] == "DOLLAR.IDX/USD"


def test_trading_on_downloaded_prices(app, dukascopy):
    """Only what the session needs is fetched, which includes the pairs that convert its money."""
    slug = app.create(form(source="duka", charts=[{"symbol": "duka:EURGBP", "timeframe": "60"}],
                           symbols=["duka:USA500.IDX/USD", "made-up:EURUSD"]))
    spec = app.to_open(slug)
    assert set(spec.trading.symbols) == {"EURGBP", "USA500.IDX/USD", "EURUSD", "GBPUSD"}
    s, problems = opened(app, slug)
    assert problems == [] and len({(c, x, t) for c, x, t in dukascopy}) == len(dukascopy)
    assert s.data.tradable == {"duka:EURGBP", "duka:EURUSD", "duka:GBPUSD"}
    with s.trading("duka:EURGBP") as e:
        q = e.quote("duka:EURGBP")
        assert q.ask - q.bid == pytest.approx(0.0002)
        e.open_trade("duka:EURGBP", Side.BUY, 1000)
    s.feed.step("60")
    assert 5 not in {datetime.fromtimestamp(t, UTC).weekday() for t in s.data.bars("duka:EURGBP").time}
    s.close()
    asked = len(dukascopy)
    opened(app, slug)[0].close()
    assert len(dukascopy) == asked
    app.change_symbols(slug, [])                                # what is traded stays
    assert "EURGBP" in app.to_open(slug).trading.symbols


# ---------------------------------------------------------------- sessions from before there were several sources

def test_a_session_of_the_first_version(app, tmp_path):
    """`first-version.fxr` was made by the app as it was on 2026-12-29."""
    app.sessions.path.mkdir(parents=True)
    path = app.sessions.file("first-version")
    shutil.copy(os.path.join(os.path.dirname(__file__), "first-version.fxr"), path)
    os.utime(path, (1000, 1000))
    info, = app.sessions.list()
    assert info.problem is None and info.used == path.stat().st_mtime == 1000
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    db.close()
    s = app.open("first-version")
    assert s.spec.trading.source.id == "made-up" and s.spec.trading.symbols is None and s.spec.references == []
    assert [c.symbol for c in s.spec.charts] == ["made-up:EURUSD", "made-up:USDJPY"]
    trade, = s.engine.open_trades
    closed, = s.engine.closed_trades
    assert trade.symbol == "made-up:GBPUSD" and closed.symbol == "made-up:EURUSD" and s.engine.profit_of(trade)
    assert s.file.undone()[0].events[0].new["symbol"] == "made-up:EURUSD"
    assert json.loads(s.file.layout)["charts"][0]["symbol"] == "GBPUSD"      # the page adds the source
    s.close()


# ---------------------------------------------------------------- symbols added to an open session

EURO = [{"symbol": "made-up:EURUSD", "timeframe": "60"}]

def test_adding_a_reference_to_an_open_session(app, toy):
    slug = app.create(form(charts=EURO, symbols=[]))
    s, _ = opened(app, slug)
    offered, problems = app.library(s)
    ids = {i.id: i for i in offered}
    assert problems == [] and "made-up:EURUSD" in ids and ids["indices:^SPX"].source_name == "Indices"
    s.feed.step("240")
    now, found = s.feed.cursor, app.fetch(s, "indices:^SPX", quiet)
    s.add(found)
    assert s.feed.cursor == now and s.feed.timeframes_of("indices:^SPX") == ["1D", "1W", "1M"]
    assert s.feed.bars("indices:^SPX", "1D").time[-1] + DAY <= now < s.data.bars("indices:^SPX").time[-1]
    assert "indices:^SPX" not in s.data.tradable and "indices:^SPX" not in s.engine.instruments
    s.add(app.fetch(s, "indices:^VIX", quiet))
    s.close()
    s, _ = opened(app, slug)                                    # it was saved with the session
    assert [(u.source.id, u.symbols) for u in s.spec.references] == [("indices", ["^SPX", "^VIX"])]
    assert len(s.feed.bars("indices:^VIX", "1D"))
    s.close()


def test_a_symbol_that_can_not_be_added(app, monkeypatch):
    s, _ = opened(app, app.create(form(charts=EURO, symbols=[])))
    monkeypatch.setenv("TOY_FAILS", "1")
    with pytest.raises(SourceError, match="no network"):
        app.fetch(s, "indices:^SPX", quiet)
    with pytest.raises(SourceError, match="has no .DAX"):
        app.fetch(s, "indices:^DAX", quiet)
    app.sources.types.pop("toy")
    found, problems = app.library(s)
    assert {i.source for i in found} == {"made-up"} and "Indices aren't available" in problems[0]
    assert s.spec.references == []
    s.close()


def test_adding_a_symbol_to_trade(app, dukascopy):
    slug = app.create(form(source="duka", charts=[{"symbol": "duka:EURUSD", "timeframe": "60"}], symbols=[]))
    s, _ = opened(app, slug)
    assert s.data.tradable == {"duka:EURUSD"}
    s.add(app.fetch(s, "duka:EURGBP", quiet))                   # GBPUSD converts its money
    assert s.data.tradable == {"duka:EURUSD", "duka:EURGBP", "duka:GBPUSD"} and s.missing_rates() == []
    with s.trading("duka:EURGBP") as e:
        t = e.open_trade("duka:EURGBP", Side.SELL, 1000)
    s.feed.step("60")
    assert s.engine.profit_of(t) != 0
    s.add(app.fetch(s, "duka:USA500.IDX/USD", quiet))
    assert "duka:USA500.IDX/USD" not in s.data.tradable
    s.close()
    s, _ = opened(app, slug)
    assert [t.symbol for t in s.engine.open_trades] == ["duka:EURGBP"]
    s.close()


def test_trading_gold(app, dukascopy):
    slug = app.create(form(source="duka", charts=[{"symbol": "duka:XAU/USD", "timeframe": "60"}], symbols=[]))
    s, _ = opened(app, slug)
    with s.trading("duka:XAU/USD") as e:
        e.open_trade("duka:XAU/USD", Side.BUY, 100)
    assert s.data.tradable == {"duka:XAU/USD"} and s.engine.open_stats().used_margin == pytest.approx(100 * 1.0801 / 50)
    s.close()


# ---------------------------------------------------------------- what to trade, and a broker without prices

BROKER = '''
from fxtreplay.plugins import Plugin
from fxtreplay.sources import Source, SourceType, SymbolInfo

class Broker(Source):
    def __init__(self, name):
        self.name = name
    def symbols(self):
        return [SymbolInfo("EUR/USD.pro", "Euro", "EUR", "USD", 5, tradable=True, lot=1000, leverage=30),
                SymbolInfo("XAUUSD", "Gold", "XAU", "USD", 2, tradable=True, market="metals", lot=10),
                SymbolInfo("ABCJPY", "Not in the prices", "ABC", "JPY", 3, tradable=True)]

class BrokerType(SourceType):
    id, name = "broker", "Broker"
    def open(self, name, params, cache):
        return Broker(name)

class BrokerPlugin(Plugin):
    id, name = "broker", "Broker"
    def source_types(self):
        return [BrokerType()]
plugin = BrokerPlugin()
'''


def test_a_broker_without_prices(app, dukascopy):
    (app.plugins_dir / "broker.py").write_text(BROKER)
    app.reload_plugins()
    app.sources.add("My broker", "broker", {})
    assert app.price_sources("made-up") == [] and set(app.price_sources("my-broker")) >= {"made-up", "duka"}
    with pytest.raises(SourceError, match="no prices of its own"):
        app.choices("my-broker")
    with pytest.raises(SourceError, match="nothing that can be traded|nothing that My broker"):
        app.choices("my-broker", "indices")
    assert [c["id"] for c in app.choices("my-broker", "duka")["symbols"]] == ["duka:EURUSD", "duka:XAU/USD"]
    assert app.missing_rates("my-broker", "EUR", "duka") == []

    charts = [{"symbol": "duka:EURUSD", "timeframe": "60"}]
    slug = app.create(form(source="my-broker", prices="duka", charts=charts, trade=["duka:XAU/USD"], symbols=["duka:EURGBP"]))
    s, problems = opened(app, slug)
    assert problems == [] and [c.id for c in s.spec.configs] == ["my-broker", "duka"]
    assert s.data.tradable == {"duka:EURUSD", "duka:XAU/USD"}       # the broker doesn't have EURGBP
    e, g = (s.engine.instruments[i] for i in ("duka:EURUSD", "duka:XAU/USD"))
    assert (e.lot_size, e.leverage, g.lot_size, g.market.id) == (1000, 30, 10, "metals")
    with s.trading("duka:EURUSD") as engine:
        engine.open_trade("duka:EURUSD", Side.BUY, 3000)
    assert s.engine.open_stats().used_margin == pytest.approx(3000 * 1.0801 / 30)
    ids = {i.id for i in app.library(s)[0]}
    assert "duka:GBPUSD" in ids and not any(i.startswith("my-broker") for i in ids)       # it has nothing for charts
    s.close()
    app.sources.remove("my-broker")
    assert app.source_problem(slug) == "missing"
    opened(app, slug)[0].close()                                    # its own copy is enough


def test_choosing_what_to_trade(app):
    slug = app.create(form(charts=EURO, symbols=[], trade=["made-up:EURJPY"]))
    spec = app.to_open(slug)
    assert spec.trading.symbols == ["EURUSD", "EURJPY", "USDJPY"]    # the chart's, the chosen, and to convert yen
    s, _ = opened(app, slug)
    assert s.data.tradable == {"made-up:EURUSD", "made-up:EURJPY", "made-up:USDJPY"}
    s.add(app.fetch(s, "made-up:GBPUSD", quiet))
    s.close()
    assert "GBPUSD" in app.to_open(slug).trading.symbols


@pytest.mark.parametrize("text, symbol, rank", [
    ("eur", "EURUSD", 0), ("usd", "EURUSD", 1), ("xauusd", "XAU/USD", 0), ("eusd", "EURUSD", 3), ("dollar", "EURUSD", 2),
    ("uer", "EURUSD", None), ("z", "EURUSD", None), ("^spx", "^SPX", 0), ("/", "XAU/USD", 2)])
def test_how_well_a_symbol_fits(text, symbol, rank):
    from fxtreplay.app import match
    assert match(text, symbol, "Something in US dollar") == rank
