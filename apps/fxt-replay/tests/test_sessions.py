import os
import random
import sqlite3
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from conftest import LAKE_START
from fxtreplay.sessions import AccountChoice, ReplaySession, SessionError, SessionFile, SessionFolder, SessionSpec
from fxtreplay.sources import Prices, QuoteBars, SourceConfig, SourceError
from fxtreplay.sources.lake import LakeParams, LakeSource
from fxtreplay.sources.synthetic import Synthetic, SyntheticParams
from fxtreplay.trading import EntryType, Kind, Reason, Side, TradingError

DAY = 86_400
START = int(datetime(2025, 3, 3, 8, tzinfo=UTC).timestamp())        # a Monday
SOURCE = SourceConfig(id="made-up", name="Made-up prices", type="synthetic")


def spec(**changes) -> SessionSpec:
    values = {"name": "London", "slug": "london", "trading": {"source": SOURCE}, "start": START, "end": START + 30 * DAY,
              "history_days": 60, "rows": 1, "cols": 2, "charts": [{"symbol": "made-up:GBPUSD"}, {"symbol": "made-up:EURUSD"}]}
    return SessionSpec(**{**values, **changes})


@pytest.fixture(scope="module")
def prices():
    return {"made-up": Synthetic("Made-up prices", SyntheticParams())}


@pytest.fixture
def folder(tmp_path):
    return SessionFolder(tmp_path / "sessions")


def state(session):
    e = session.engine
    return e.now, e.next_id, e.events, e.open_trades, e.closed_trades, e.orders, e.balance, e.open_stats()


# ---------------------------------------------------------------- settings and files

@pytest.mark.parametrize("wrong", [{"end": START}, {"rows": 5}, {"charts": []}, {"slug": "../x"}, {"name": ""},
                                   {"cols": 1}, {"account": {"balance": 0}}])
def test_wrong_settings_are_refused(wrong):
    with pytest.raises(ValidationError):
        spec(**wrong)


def test_the_folder(folder):
    assert folder.list() == []
    assert folder.free_slug("  London Breakouts! ") == "london-breakouts" and folder.free_slug("日本") == "untitled"
    folder.create(spec()).close()
    assert folder.free_slug("London") == "london-2"
    with pytest.raises(SessionError, match="already exists"):
        folder.create(spec())
    info, = folder.list()
    assert (info.slug, info.spec, info.clock, info.progress) == ("london", spec(), START * 1000, 0.0)
    folder.delete("london")
    assert folder.list() == [] and list(folder.path.iterdir()) == []


def test_listing_does_not_count_as_using(folder, prices):
    for slug in ("old", "new"):
        folder.create(spec(slug=slug)).close()
    os.utime(folder.file("old"), (1000, 1000))
    assert [s.slug for s in folder.list()] == [s.slug for s in folder.list()] == ["new", "old"]
    s = ReplaySession(folder.open("old"), prices)
    s.feed.step("60")
    s.close()
    assert [s.slug for s in folder.list()] == ["old", "new"]
    assert not [p for p in folder.path.iterdir() if p.suffix != ".fxr"]


def test_open_only_once(folder):
    file = folder.create(spec())
    with pytest.raises(SessionError, match="open in another window"):
        folder.open("london")
    with pytest.raises(SessionError, match="open in another window"):
        folder.delete("london")
    assert "another window" in folder.list()[0].problem
    file.close()
    folder.open("london").close()


def test_files_that_cannot_be_opened(folder):
    folder.create(spec()).close()
    db = sqlite3.connect(folder.file("london"))
    db.execute("PRAGMA user_version = 99")
    db.close()
    folder.file("text").write_text("hello " * 500)
    folder.file("empty").touch()
    problems = {s.slug: s.problem for s in folder.list()}
    assert "newer version" in problems["london"]
    assert "isn't a session" in problems["text"] and "isn't a session" in problems["empty"]
    with pytest.raises(SessionError, match="doesn't exist"):
        folder.open("nope")


def test_a_failed_save_changes_nothing(folder, prices):
    session = ReplaySession(folder.create(spec()), prices)
    with session.trading("made-up:EURUSD") as engine:
        engine.open_trade("made-up:EURUSD", Side.BUY, 1000)
    good = session.file.events()
    with pytest.raises(Exception):
        session.file.save(1, [*good, object()], 9)
    assert session.file.events() == good and session.file.clock == START * 1000
    session.close()


# ---------------------------------------------------------------- replaying

def test_the_clock_stays_inside_the_session(folder, prices):
    s = ReplaySession(folder.create(spec()), prices)
    assert s.feed.cursor == START == s.feed.seek(0)
    assert len(s.feed.bars("made-up:EURUSD", "1D")) > 35                        # history before the start
    assert s.feed.seek(START * 2) <= START + 30 * DAY and s.feed.at_end
    assert list(s.data.symbols)[:2] == ["made-up:GBPUSD", "made-up:EURUSD"]
    s.close()


def test_trades_survive_reopening(folder, prices):
    s = ReplaySession(folder.create(spec()), prices)
    s.feed.step("60")
    with s.trading("made-up:EURUSD") as e:
        price = e.quote("made-up:EURUSD").ask
        e.open_trade("made-up:EURUSD", Side.BUY, 10_000, stop=price - 0.0100, trail=0.0100, tags=["a"], note="why")
    with s.trading("made-up:USDJPY") as e:
        low = e.quote("made-up:USDJPY").bid - 0.05
        e.place_order("made-up:USDJPY", Side.BUY, EntryType.LIMIT, 5_000, low, stop=low - 1)
    for _ in range(40):
        s.feed.step("15")
    s.file.save_layout("{}")
    with s.trading() as e:
        e.set_note(e.events[0].seq, "a better reason")
    before = state(s)
    assert len(before[2]) > 3                                           # the stop trailed or the order filled
    s.close()

    again = ReplaySession(folder.open("london"), prices)
    assert state(again) == before and again.file.layout == "{}"
    assert again.engine.events[0].note == "a better reason"
    again.close()


def test_a_crash_loses_nothing(folder, prices):
    s = ReplaySession(folder.create(spec()), prices)
    with s.trading("made-up:EURUSD") as e:
        e.open_trade("made-up:EURUSD", Side.SELL, 1000)
    s.feed.step("60")
    copy = folder.file("copy")                                          # what is on disk without closing
    for end in ("", "-wal"):
        copy.with_name(copy.name + end).write_bytes(folder.file("london").with_name("london.fxr" + end).read_bytes())
    again = ReplaySession(folder.open("copy"), prices)
    assert state(again) == state(s)
    again.close()
    s.close()


def test_rewinding_asks_first_and_keeps_what_was_undone(folder, prices):
    s = ReplaySession(folder.create(spec()), prices)
    s.feed.step("60")
    with s.trading("made-up:EURUSD") as e:
        e.open_trade("made-up:EURUSD", Side.BUY, 1000)
    opened = s.feed.cursor
    s.feed.step("60")
    assert s.undone_by(s.feed.previous("60")) == []                     # back to where it was opened
    s.feed.step_back("60")
    assert s.feed.cursor == opened and len(s.engine.open_trades) == 1
    assert [x.kind for x in s.undone_by(s.feed.previous("60"))] == [Kind.TRADE_OPENED]
    s.feed.step_back("60")
    assert s.engine.events == s.file.events() == [] and s.engine.balance == 10_000
    undone, = s.file.undone()
    assert (undone.left_at, undone.went_to) == (opened * 1000, START * 1000) and len(undone.events) == 1
    with s.trading("made-up:EURUSD") as e:
        assert e.open_trade("made-up:EURUSD", Side.BUY, 1000).id > 1            # numbers are never used again
    s.close()
    again = ReplaySession(folder.open("london"), prices)
    assert len(again.engine.events) == 1 and len(again.file.undone()) == 1
    again.close()


def test_steps_and_one_jump_give_the_same_trades(folder, prices):
    """Every bar counts for a traded symbol, however far the clock moves at once."""
    results = []
    for slug, tf in (("small", "5"), ("large", None)):
        s = ReplaySession(folder.create(spec(slug=slug)), prices)
        with s.trading("made-up:EURUSD", "made-up:USDJPY") as e:
            q = e.quote("made-up:EURUSD")
            e.open_trade("made-up:EURUSD", Side.BUY, 10_000, stop=q.bid - 0.0040, target=q.bid + 0.0030, trail=0.0040)
            q = e.quote("made-up:USDJPY")
            e.place_order("made-up:USDJPY", Side.SELL, EntryType.LIMIT, 10_000, q.bid + 0.2, stop=q.bid + 0.7)
        end = START + 5 * DAY
        while tf and s.feed.cursor < end:
            s.feed.step(tf)
        s.feed.seek(end)
        results.append([(x.kind, x.trade, x.new) for x in s.engine.events if x.kind is not Kind.TRADE_TRAILED])
        assert s.engine.quotes["made-up:EURUSD"] == s.data.quote("made-up:EURUSD", s.feed.cursor)
        s.close()
    assert results[0] == results[1] and len(results[0]) >= 3


def test_random_use_with_reopening(folder, prices):
    """Moves, trades and rewinds in any order; the file always gives back the same session."""
    rng = random.Random(5)
    folder.create(spec()).close()
    s = ReplaySession(folder.open("london"), prices)
    symbols = ["made-up:EURUSD", "made-up:USDJPY", "made-up:EURJPY", "made-up:GBPUSD"]
    for n in range(400):
        what = rng.random()
        if what < 0.5:
            s.feed.step(rng.choice(["1", "15", "60", "240"]))
        elif what < 0.6:
            back = s.feed.previous(rng.choice(["15", "240"]))
            expected = s.undone_by(back)
            seen = s.engine.events
            s.feed.seek(back)
            gone = [x for x in seen if x not in s.engine.events and x.kind is not Kind.TRADE_TRAILED]
            assert gone == expected
        else:
            symbol, side = rng.choice(symbols), rng.choice(list(Side))
            try:
                with s.trading(symbol) as e:
                    if e.open_trades and rng.random() < 0.4:
                        e.close_trade(rng.choice(e.open_trades).id)
                    else:
                        q = e.quote(symbol).to_close(side)
                        e.open_trade(symbol, side, 1000, stop=q * (1 - 0.002 * side.sign), trail=q * 0.002)
            except TradingError:
                pass                                                    # e.g. the other direction is open
        if n % 25 == 0:
            before = state(s)
            s.close()
            s = ReplaySession(folder.open("london"), prices)
            assert state(s) == before
    assert len(s.engine.closed_trades) > 20 and s.file.undone()
    s.close()


def test_listeners_hear_about_moves_and_trades(folder, prices):
    s = ReplaySession(folder.create(spec()), prices)
    heard = []
    s.listen(lambda: heard.append(s.engine.now))
    s.feed.step("5")
    with s.trading("made-up:EURUSD") as e:
        e.open_trade("made-up:EURUSD", Side.BUY, 1000)
    assert len(heard) == 2 and heard[0] == s.feed.cursor * 1000
    s.close()


def test_duplicate(folder, prices):
    s = ReplaySession(folder.create(spec()), prices)
    with s.trading("made-up:EURUSD") as e:
        e.open_trade("made-up:EURUSD", Side.BUY, 1000)
    s.feed.step("60")
    events, clock = s.engine.events, s.engine.now
    s.close()
    assert folder.duplicate("london", "Second try") == "second-try"
    assert folder.duplicate("london", "Second try", trades=False) == "second-try-2"
    copy, empty = folder.open("second-try"), folder.open("second-try-2")
    assert copy.events() == events and copy.clock == clock and copy.spec.name == "Second try"
    assert empty.events() == [] and empty.clock == START * 1000 and empty.next_id == 1
    copy.close(), empty.close()


def test_currencies_without_a_rate(folder, prices):
    s = ReplaySession(folder.create(spec(account=AccountChoice(currency="SEK"))), prices)
    assert "USD" in s.missing_rates()
    with pytest.raises(TradingError):
        with s.trading("made-up:EURUSD") as e:
            e.open_trade("made-up:EURUSD", Side.BUY, 1000)
    s.close()
    fixed = AccountChoice(fixed_rates={"JPY": 0.007})
    s = ReplaySession(folder.create(spec(slug="b", account=fixed)), prices)
    assert s.missing_rates() == []
    s.close()


def test_dates_the_source_lacks(folder, prices):
    long_ago = spec(start=START - 5000 * DAY, end=START - 4900 * DAY)
    with pytest.raises(SourceError, match="GBPUSD, EURUSD"):
        ReplaySession(folder.create(long_ago), prices)


# ---------------------------------------------------------------- closed markets

class WithBreak(Synthetic):
    """GBPUSD rests from 17:00 to 18:00 UTC, like gold does in New York, and has a quiet spell of 20 minutes."""

    def quotes(self, symbol, start, end):
        q = super().quotes(symbol, start, end)
        if symbol != "GBPUSD":
            return q
        minute = q.time // 60 % 1440
        open_ = (minute // 60 != 17) & ~((minute >= 600) & (minute < 620))
        return QuoteBars(q.time[open_], *(Prices(*(p[open_] for p in side)) for side in (q.bid, q.ask)))


def test_a_closed_market(folder):
    s = ReplaySession(folder.create(spec()), {"made-up": WithBreak("Made-up prices", SyntheticParams())})
    gold, euro, resolution = "made-up:GBPUSD", "made-up:EURUSD", 60
    assert s.data.symbols[gold].resolution == resolution
    at = lambda hour, minute=0: s.feed.seek(START - 8 * 3600 + hour * 3600 + minute * 60)      # noqa: E731
    at(10, 10)
    assert s.closed(gold) == ""                                      # quiet, not closed
    at(16, 59)
    with s.trading(gold) as e:
        first = e.open_trade(gold, Side.BUY, 2000)
    for hour, minute in ((17, 0), (17, 30), (18, 0)):                # at 18:00 the last price is still the old one
        at(hour, minute)
        assert s.closed(gold) == "The market for GBPUSD is closed. Its next price comes on Mon 03 Mar, 18:01 UTC."
        assert s.closed(euro) == ""
        with s.trading(gold, euro) as e:
            for act in (lambda: e.open_trade(gold, Side.BUY, 1000), lambda: e.close_trade(first.id)):
                with pytest.raises(TradingError, match="GBPUSD is closed"):
                    act()
            price = e.quote(gold).bid
            e.change_trade(first.id, stop=round(price - 0.01 - hour / 1e5 - minute / 1e6, 5))
            e.cancel_order(e.place_order(gold, Side.BUY, EntryType.LIMIT, 1000, round(price - 0.02, 5)).id)
            e.close_trade(e.open_trade(euro, Side.SELL, 1000).id)
    at(18, 1)
    with s.trading(gold) as e:
        e.close_trade(first.id)
    s.feed.seek(START + 5 * DAY)                                     # Saturday
    assert "Sun 09 Mar" in s.closed(euro) or "Mon 10 Mar" in s.closed(euro)
    s.close()


# ---------------------------------------------------------------- on a lake

def test_on_a_lake_ticks_decide(folder, lake_root):
    """Stop and target in the same minute: with ticks the result isn't a guess."""
    first = int(LAKE_START.timestamp())
    s = ReplaySession(folder.create(spec(start=first + 3600, end=first + 4 * DAY, cols=1,
                                         charts=[{"symbol": "made-up:USDJPY"}])),
                      {"made-up": LakeSource("Lake", LakeParams(root=str(lake_root)))})
    reads = []
    real = s.data.sources["made-up"].ticks
    s.data.sources["made-up"].ticks = lambda *a: reads.append(a) or real(*a)
    for _ in range(30):
        with s.trading("made-up:USDJPY") as e:
            q = e.quote("made-up:USDJPY").bid
            e.open_trade("made-up:USDJPY", Side.BUY, 1000, stop=q - 0.003, target=q + 0.003)
        s.feed.step("30")
    assert len(s.engine.closed_trades) >= 29 and reads and s.warning is None
    for t in s.engine.closed_trades:
        later = real("USDJPY", t.at, t.at + 30 * 60_000)
        hit = next(x for x in later if x.bid <= t.stop or x.bid >= t.target)
        assert t.closes[0].reason is (Reason.STOP if hit.bid <= t.stop else Reason.TARGET) and not t.ambiguous

    def broken(*_):
        raise SourceError("the ticks can't be read")
    s.data.sources["made-up"].ticks = broken
    for _ in range(40):
        with s.trading("made-up:USDJPY") as e:
            q = e.quote("made-up:USDJPY").bid
            e.open_trade("made-up:USDJPY", Side.BUY, 1000, stop=q - 0.003, target=q + 0.003)
        s.feed.step("30")
    assert "ticks" in s.warning and s.engine.now == s.feed.cursor * 1000    # it went on with the bars
    s.close()
