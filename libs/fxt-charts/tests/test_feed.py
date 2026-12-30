from datetime import datetime, timezone

import numpy as np
import pytest

from fxtcharts.core.bars import NEW_YORK, TIMEFRAMES, Bars
from fxtcharts.core.feed import ReplayFeed


def ts(*args):
    return int(datetime(*args, tzinfo=timezone.utc).timestamp())


def same(a: Bars, b: Bars):
    for c in Bars.__slots__:
        np.testing.assert_array_equal(getattr(a, c), getattr(b, c), err_msg=c)


def test_market_hours(source):
    t = source.bars("EURUSD").time
    local = [datetime.fromtimestamp(int(x), NEW_YORK) for x in t[np.r_[True, np.diff(t) > 60]][1:]]
    assert {(d.weekday(), d.hour, d.minute) for d in local} == {(6, 17, 0)}       # reopens Sunday 17:00, all year
    assert len(np.unique(t)) == len(t)


def test_prices_are_sane_and_repeatable(source):
    from fxtcharts.demo.synthetic import SyntheticSource
    for i in source.instruments():
        b = source.bars(i.symbol)
        assert (b.high >= np.maximum(b.open, b.close)).all() and (b.low <= np.minimum(b.open, b.close)).all()
        assert 0.5 < b.close.min() / b.close[0] and b.close.max() / b.close[0] < 2
    same(SyntheticSource().bars("USDJPY"), source.bars("USDJPY"))


@pytest.mark.parametrize("tf", TIMEFRAMES)
def test_no_lookahead(source, cut, tf):
    """Bars at any cursor are the ones you'd get if the later data didn't exist."""
    feed = ReplayFeed(source)
    cursors = [ts(2025, 3, 12, 12, 14), ts(2025, 3, 12, 12, 0), ts(2025, 3, 9, 21, 1),      # DST Sunday open
               ts(2025, 3, 14, 20, 59), ts(2025, 3, 15, 12, 0), ts(2025, 11, 2, 22, 7)]
    for cursor in cursors:
        feed.seek(cursor)
        blind = ReplayFeed(cut(source, cursor))
        same(feed.bars("GBPUSD", tf, limit=300), blind.bars("GBPUSD", tf, limit=300))


def test_daily_and_weekly_sessions(feed):
    for tf, days in (("1D", {0, 1, 2, 3, 6}), ("1W", {6})):
        opens = [datetime.fromtimestamp(int(t), NEW_YORK) for t in feed.bars("EURUSD", tf).time[1:]]
        assert {d.weekday() for d in opens} == days and {(d.hour, d.minute) for d in opens} == {(17, 0)}


@pytest.mark.parametrize("step", ["1", "15", "240", "1D"])
def test_updates_rebuild_the_same_bars(feed, step):
    """Applying each step's changes gives exactly what a fresh load gives."""
    held = {tf: {r[0]: r for r in feed.bars("EURUSD", tf).rows()} for tf in ("5", "60", "240", "1D", "1W", "1M")}
    for _ in range(40):
        before = feed.cursor
        feed.step(step)
        assert feed.cursor > before
        for tf, bars in held.items():
            bars.update({r[0]: r for r in feed.changed("EURUSD", tf, before).rows()})
    for tf, bars in held.items():
        assert list(bars.values()) == feed.bars("EURUSD", tf).rows(), tf


def test_stepping(feed):
    assert feed.step("60") == ts(2025, 3, 12, 13, 0)              # from 12:14 to the end of that hour
    assert feed.step("60") == ts(2025, 3, 12, 14, 0)
    assert feed.step_back("60") == ts(2025, 3, 12, 13, 0)
    feed.seek(ts(2025, 3, 14, 21, 0))                             # Friday close (EDT)
    assert feed.step("60") == ts(2025, 3, 16, 22, 0)              # first hour after the weekend
    feed.seek(feed.last)
    assert feed.at_end and feed.step("60") == feed.last
    feed.seek(0)
    assert feed.cursor == feed.first and feed.step_back("1D") == feed.first


def test_ranges(feed):
    b = feed.bars("EURUSD", "60")
    same(feed.bars("EURUSD", "60", int(b.time[-50]), int(b.time[-10])), b[slice(len(b) - 50, len(b) - 9)])
    same(feed.bars("EURUSD", "60", end=int(b.time[-10]), limit=5), b[slice(len(b) - 14, len(b) - 9)])
    assert len(feed.bars("EURUSD", "60", start=feed.last)) == 0
    with pytest.raises(ValueError):
        feed.bars("NOPE", "60")
    with pytest.raises(ValueError):
        feed.bars("EURUSD", "7")


class Hourly:
    """A source that only has 1-hour bars."""

    name, resolution = "hourly", 3600

    def __init__(self, base):
        self.base = base

    def instruments(self):
        return self.base.instruments()

    def bars(self, symbol):
        from fxtcharts.core.bars import Series
        full = Series(self.base.bars(symbol), "60").full
        return Bars(full.time // 3600 * 3600, *(getattr(full, c) for c in Bars.__slots__[1:]))


def test_a_coarse_source_limits_timeframes_and_steps(source):
    feed = ReplayFeed(Hourly(source), ts(2025, 3, 12, 12, 0))
    assert feed.timeframes == ["60", "240", "1D", "1W", "1M"]
    with pytest.raises(ValueError):
        feed.bars("EURUSD", "15")
    fine = ReplayFeed(source, feed.cursor)
    for _ in range(5):                                            # same bars as from 1-minute data
        for tf in feed.timeframes:
            a, b = feed.bars("EURUSD", tf, limit=50), fine.bars("EURUSD", tf, limit=50)
            for c in ("open", "high", "low", "close"):
                np.testing.assert_array_equal(getattr(a, c), getattr(b, c), err_msg=f"{tf} {c}")
        assert feed.step("60") == fine.step("60")


def test_listeners(feed):
    calls = []
    stop = feed.listen(lambda before, reload: calls.append((before, reload)))
    start = feed.cursor
    feed.step("60")
    feed.seek(start)
    feed.seek(start)                                              # no move, no call
    assert [c[1] for c in calls] == [False, True] and calls[0][0] == start
    stop()
    feed.step("60")
    assert len(calls) == 2


def test_lead_adds_earlier_bars(feed):
    b = feed.bars("EURUSD", "60")
    same(feed.bars("EURUSD", "60", start=int(b.time[-5]), lead=3), b[slice(len(b) - 8, len(b))])


def test_the_clock_can_be_kept_from_going_back_too_far(source):
    whole = ReplayFeed(source)
    start = whole.first + 10 * 86_400
    feed = ReplayFeed(source, first=start)
    assert feed.first == feed.seek(0) == start
    assert len(feed.bars("EURUSD", "1D")) > 5
    assert feed.step_back("240") == start


def test_previous_tells_where_step_back_goes(source):
    feed = ReplayFeed(source)
    for tf in ("1", "60", "1D"):
        where = feed.previous(tf)
        assert where < feed.cursor and feed.step_back(tf) == where


def test_months_are_calendar_months_of_whole_sessions(source):
    feed = ReplayFeed(source)
    days, months = feed.bars("EURUSD", "1D"), feed.bars("EURUSD", "1M")
    assert len(months) == 25                                        # 2024, 2025, and the evening of 31 December 2025
    march = int(np.searchsorted(months.time, ts(2024, 3, 1)))
    assert months.time[march] == ts(2024, 3, 1)
    # Friday 1 March began on Thursday evening; Easter Monday's session began on 31 March and is April's.
    inside = (days.time >= ts(2024, 2, 29, 22)) & (days.time < ts(2024, 3, 31, 21))
    assert inside.sum() == 21
    assert (months.open[march], months.close[march]) == (days.open[inside][0], days.close[inside][-1])
    assert (months.high[march], months.low[march]) == (days.high[inside].max(), days.low[inside].min())
