""" fxtlab.manager.sources.session_box and policies.SessionExit. """
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.manager.broker import BrokerConfig, run_policy
from fxtlab.manager.clock import clock_minutes, in_window, local_minute, span_minutes
from fxtlab.manager.market import MarketData
from fxtlab.manager.policies import SessionExit
from fxtlab.manager.sources import SessionBoxConfig, session_box_proposals, session_boxes
from fxtlab.manager.testing import minute_bars, random_walk_minutes

T0 = datetime(2024, 1, 8, tzinfo=UTC)                       # Monday; January = EST (UTC-5)
SESSION = date(2024, 1, 10)                                 # box Tue 19:00 -> Wed 02:00 NY = Wed 00:00 -> 07:00 UTC
BOX_END = datetime(2024, 1, 10, 7, tzinfo=UTC)


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2024, 1, day, hour, minute, tzinfo=UTC)


def _path(moves: dict[datetime, float], until: datetime = datetime(2024, 1, 10, 20, tzinfo=UTC)) -> MarketData:
    """ Flat 150.00 minute bars from T0, with the close set at the given minutes (held until the next). """
    times = pl.datetime_range(T0, until, "1m", closed="left", time_unit="us", time_zone="UTC", eager=True)
    close = np.full(len(times), 150.0)
    for t, p in sorted(moves.items()):
        close[int((t - T0) / timedelta(minutes=1)):] = p
    return MarketData.from_frames("EURJPY", minute_bars(times, close, spread=0.02))


# box: up to 150.20 and down to 149.90 (back to 150.00 after each); then a poke to 150.25 at 07:20,
# back to 150.10, and a hold above the box from 07:35
MOVES = {
    _at(10, 2): 150.20, _at(10, 2, 1): 150.0, _at(10, 4): 149.90, _at(10, 4, 1): 150.0,
    _at(10, 7, 20): 150.25, _at(10, 7, 21): 150.10, _at(10, 7, 35): 150.30,
}


#! ---- clock ---------------------------------------------------------------------
def test_clock_helpers():
    assert clock_minutes("02:30") == 150 and span_minutes(clock_minutes("19:00"), clock_minutes("02:00")) == 420
    assert in_window(clock_minutes("23:00"), clock_minutes("19:00"), clock_minutes("02:00"))
    assert not in_window(clock_minutes("02:00"), clock_minutes("19:00"), clock_minutes("02:00"))
    assert local_minute(int(BOX_END.timestamp() * 1e6), "America/New_York") == 120
    with pytest.raises(ValueError):
        clock_minutes("2:3")
    with pytest.raises(ValueError):
        SessionBoxConfig(box_start="25:00")
    with pytest.raises(ValueError):
        SessionBoxConfig(box_start="02:00", box_end="02:00")
    with pytest.raises(ValueError):
        SessionBoxConfig(close_minutes=7)


#! ---- the box and its breaks -------------------------------------------------------
def test_range_box_and_breaks():
    md = _path(MOVES)
    box = session_boxes(md, SessionBoxConfig(entry="close")).filter(pl.col("session") == SESSION).row(0, named=True)
    assert (box["box_start"], box["box_end"], box["trade_end"]) == (_at(10, 0), BOX_END, _at(10, 12))
    assert (box["box_high"], box["box_low"]) == pytest.approx((150.20, 149.90))
    assert box["height_pips"] == pytest.approx(30) and box["coverage"] == 1.0
    assert box["up_time"] == _at(10, 7, 45) and box["down_time"] is None      # the 07:30 bar closes at 150.30

    touch = session_boxes(md, SessionBoxConfig(entry="touch")).filter(pl.col("session") == SESSION)
    assert touch["up_time"][0] == _at(10, 7, 21)                             # the 07:20 minute's close


def test_follow_fade_stops_and_targets():
    md = _path(MOVES)
    p = session_box_proposals(md, SessionBoxConfig(entry="touch", tp_box=1.0)).filter(
        pl.col("time").dt.date() == SESSION).row(0, named=True)
    assert (p["side"], p["time"]) == (1, _at(10, 7, 21))
    assert p["stop_loss"] == pytest.approx(149.90) and p["take_profit"] == pytest.approx(150.50)
    assert p["target_price"] == p["take_profit"]

    f = session_box_proposals(md, SessionBoxConfig(entry="touch", side_rule="fade", stop_box=0.5)).filter(
        pl.col("time").dt.date() == SESSION).row(0, named=True)
    assert f["side"] == -1 and f["stop_loss"] == pytest.approx(150.35) and f["take_profit"] is None


def test_first_only_and_both_ways():
    md = _path(MOVES | {_at(10, 9): 149.80})                                # later breaks the bottom too
    cfg = SessionBoxConfig(entry="close")
    one = session_box_proposals(md, cfg).filter(pl.col("time").dt.date() == SESSION)
    both = session_box_proposals(md, cfg.model_copy(update={"first_only": False})).filter(
        pl.col("time").dt.date() == SESSION)
    assert one["side"].to_list() == [1]
    assert both["side"].to_list() == [1, -1] and both["time"][1] == _at(10, 9, 15)


def test_trade_window_and_coverage():
    md = _path({**MOVES, _at(10, 7, 35): 150.10, _at(10, 12, 30): 150.40})  # only breaks after trade_end
    assert session_boxes(md, SessionBoxConfig()).filter(pl.col("session") == SESSION)["up_time"][0] is None
    # drop most of the box window: the session is skipped
    sparse = md.minutes.filter(~pl.col("time").is_between(_at(10, 0), _at(10, 5)))
    md2 = MarketData.from_frames("EURJPY", sparse)
    assert SESSION not in session_boxes(md2, SessionBoxConfig())["session"].to_list()


def test_symmetric_box():
    md = _path(MOVES)
    cfg = SessionBoxConfig(box="symmetric", box_atr=2.0)
    box = session_boxes(md, cfg).filter(pl.col("session") == SESSION).row(0, named=True)
    assert box["box_high"] == pytest.approx(150.0 + box["atr"])               # last close 150.00 +- 2 ATR / 2
    assert box["height_atr"] == pytest.approx(2.0)
    assert session_boxes(md, cfg.model_copy(update={"max_box_atr": 1.5})).is_empty()


def test_follows_dst():
    md = MarketData.from_frames("EURJPY", random_walk_minutes(2021, 2021, seed=3))
    b = session_boxes(md, SessionBoxConfig())
    hours = dict(zip(b["session"].dt.month(), b["box_end"].dt.hour(), strict=False))
    assert hours[1] == 7 and hours[7] == 6                                    # 02:00 New York, EST vs EDT
    assert b["session"].dt.weekday().max() <= 5                               # no Saturday sessions


#! ---- controls and point in time ---------------------------------------------------
def test_random_side_control():
    md = MarketData.from_frames("EURJPY", random_walk_minutes(2021, 2021, seed=4))
    follow = session_box_proposals(md, SessionBoxConfig())
    rnd = session_box_proposals(md, SessionBoxConfig(side_rule="random", seed=1))
    assert follow["time"].equals(rnd["time"])
    agree = (follow["side"] == rnd["side"]).mean()
    assert 0.35 < agree < 0.65
    assert rnd.equals(session_box_proposals(md, SessionBoxConfig(side_rule="random", seed=1)))


@pytest.mark.parametrize("entry", ["touch", "close"])
def test_point_in_time(entry):
    m = random_walk_minutes(2021, 2021, seed=5)
    cut = datetime(2021, 6, 16, 9, 7, tzinfo=UTC)
    changed = m.with_columns(
        pl.when(pl.col("time") >= cut).then(pl.col(c) + 0.5).otherwise(pl.col(c)).alias(c)
        for c in m.columns if c != "time")
    cfg = SessionBoxConfig(entry=entry, first_only=False)
    a = session_box_proposals(MarketData.from_frames("EURJPY", m), cfg).filter(pl.col("time") <= cut)
    b = session_box_proposals(MarketData.from_frames("EURJPY", changed), cfg).filter(pl.col("time") <= cut)
    assert a.height > 50 and a.equals(b)


#! ---- the clock exit ----------------------------------------------------------------
def test_session_exit_closes_at_end():
    md = _path(MOVES)
    props = session_box_proposals(md, SessionBoxConfig(entry="close")).filter(pl.col("time").dt.date() == SESSION)
    res = run_policy(props, md, SessionExit(start="02:00", end="12:00"), BrokerConfig(decision_minutes=15))
    ep = res.episodes.row(0, named=True)
    assert ep["accepted"] and ep["entry_time"] == _at(10, 7, 45)
    assert ep["exit_reason"] == "close" and ep["exit_time"] == _at(10, 17)    # 12:00 New York
    assert SessionExit(tp_r=2, trail="mid").name == "session[12:00,2R,mid]"
    with pytest.raises(ValueError):
        SessionExit(start="12:00", end="12:00")


def test_random_walk_loses_the_spread():
    md = MarketData.from_frames("EURJPY", random_walk_minutes(2020, 2021, seed=6))
    cfg = BrokerConfig(decision_minutes=15)
    res = run_policy(session_box_proposals(md, SessionBoxConfig()), md, SessionExit(), cfg, record_steps=False)
    eps = res.episodes.filter(pl.col("accepted"))
    assert eps.height > 400
    assert eps["gross_bp"].mean() == pytest.approx(0.0, abs=3 * eps["gross_bp"].std() / eps.height ** 0.5)
    assert eps["net_bp"].mean() < eps["gross_bp"].mean()
