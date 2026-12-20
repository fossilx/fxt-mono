""" fxtlab.manager.broker: hand-built paths where every fill can be worked out by hand.

Setup shared by most tests (JPY pair, pip 0.01):
    mid starts at 150.00, spread 0.02 (bid = mid - 0.01, ask = mid + 0.01)
    ATR = 0.10 (hourly bars with a 0.10 range), default stop 1.5 ATR = 0.15
    long entry = ask open 150.01 -> stop 149.86, R = 0.15
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.manager.broker import (
    DECLINE, Action, BrokerConfig, EntryDecision, TradeState, run_policy, simulate_episode, valid_actions,
    minutes_to_weekend,
)
from fxtlab.manager.contract import ProposalError, check_proposals, proposal_id
from fxtlab.manager.market import MarketData, atr_table, weekend_mask
from fxtlab.manager.policies import BreakevenTrail, Fixed, PartialTrail, TimeDecay, TrailOnly, default_policies
from fxtlab.manager.testing import minute_bars, random_walk_minutes

T0 = datetime(2024, 1, 9, 10, tzinfo=UTC)          # a Tuesday
CFG = BrokerConfig(min_stop_bp=0.0, slippage_pips=0.0)


#!-- helpers
def _hours(t0: datetime, n: int = 30) -> pl.DataFrame:
    """ n flat hourly bars ending at t0 (last close = t0): ATR(20) = 0.10. """
    t = [t0 - timedelta(hours=n - i) for i in range(n)]
    return pl.DataFrame({"time": t, "mid_open": 150.0, "mid_high": 150.05, "mid_low": 149.95, "mid_close": 150.0,
                         "bid_close": 149.99, "ask_close": 150.01, "spread_mean": 0.02}).with_columns(
        pl.col("time").cast(pl.Datetime("us", "UTC")))


def _market(path: list[float] | np.ndarray, *, t0: datetime = T0, open_: np.ndarray | None = None,
            high=None, low=None) -> MarketData:
    t = [t0 + timedelta(minutes=i) for i in range(len(path))]
    m = minute_bars(t, path, open=open_, high=high, low=low, spread=0.02, first_open=150.0)
    return MarketData.from_frames("EURJPY", m, _hours(t0))


def _prop(side: int = 1, t: datetime = T0, **kw) -> dict:
    return {"proposal_id": proposal_id("test", "EURJPY", t), "symbol": "EURJPY", "side": side, "time": t,
            "size": 1.0, "source_id": "test"} | kw


def _ramp(start: float, step: float, n: int) -> np.ndarray:
    return start + step * np.arange(1, n + 1)


class Script:
    """ Policy that plays fixed actions at given steps (HOLD otherwise). """
    name = "script"

    def __init__(self, actions: dict[int, Action] | None = None, decision: EntryDecision = EntryDecision(1.0, None)):
        self.actions, self.decision = actions or {}, decision
        self.seen: list[TradeState] = []

    def entry(self, view):
        return self.decision

    def step(self, state):
        self.seen.append(state)
        return self.actions.get(state.step, Action.HOLD)


#!-- market data
def test_atr_is_known_at_bar_close():
    md = _market(np.full(10, 150.0))
    assert md.atr_at(int(T0.timestamp() * 1e6)) == pytest.approx(0.10)
    assert np.isnan(md.atr_at(int((T0 - timedelta(hours=12)).timestamp() * 1e6)))   # before 20 bars


def test_weekend_window():
    fri = datetime(2024, 1, 12, tzinfo=UTC)
    ts = [fri.replace(hour=19, minute=59), fri.replace(hour=20), fri + timedelta(days=2, hours=21, minutes=59),
          fri + timedelta(days=2, hours=22)]
    us = np.array([int(t.timestamp() * 1e6) for t in ts])
    assert weekend_mask(us, 20, 22).tolist() == [False, True, True, False]
    assert minutes_to_weekend(int(fri.replace(hour=19).timestamp() * 1e6), 20) == 60


#!-- stops and targets
def test_long_stop():
    md = _market(_ramp(150.0, -0.01, 40))
    ep = simulate_episode(_prop(), md, Fixed(tp_r=None), CFG)
    s = ep.summary
    assert s["accepted"] and s["entry_price"] == pytest.approx(150.01)
    assert s["stop_price"] == pytest.approx(149.86) and s["r_price"] == pytest.approx(0.15)
    assert s["exit_reason"] == "stop" and s["net_r"] == pytest.approx(-1.0)
    assert [f["kind"] for f in ep.fills] == ["entry", "stop"]


def test_gap_through_stop_fills_at_open():
    path = np.full(20, 150.0)
    path[5:] = 149.50
    md = _market(path, open_=path)                  # minute 5 opens at 149.50: a gap
    s = simulate_episode(_prop(), md, Fixed(tp_r=None), CFG).summary
    assert s["exit_reason"] == "stop"
    assert s["net_r"] == pytest.approx((149.49 - 150.01) / 0.15)


def test_take_profit():
    md = _market(_ramp(150.0, 0.01, 60))
    s = simulate_episode(_prop(), md, Fixed(tp_r=2.0), CFG).summary
    assert s["take_profit"] == pytest.approx(150.31)
    assert s["exit_reason"] == "take_profit" and s["net_r"] == pytest.approx(2.0)


def test_stop_wins_when_both_in_one_minute():
    path = np.full(10, 150.0)
    high, low = path + 0.0, path + 0.0
    high[3], low[3] = 151.0, 149.0                  # one bar through both
    md = _market(path, high=high, low=low)
    s = simulate_episode(_prop(), md, Fixed(tp_r=2.0), CFG).summary
    assert s["exit_reason"] == "stop" and s["net_r"] == pytest.approx(-1.0)


def test_short_is_the_mirror():
    md = _market(_ramp(150.0, 0.01, 40))
    s = simulate_episode(_prop(side=-1), md, Fixed(tp_r=None), CFG).summary
    assert s["entry_price"] == pytest.approx(149.99) and s["stop_price"] == pytest.approx(150.14)
    assert s["exit_reason"] == "stop" and s["net_r"] == pytest.approx(-1.0)
    md = _market(_ramp(150.0, -0.01, 60))
    s = simulate_episode(_prop(side=-1), md, Fixed(tp_r=2.0), CFG).summary
    assert s["exit_reason"] == "take_profit" and s["net_r"] == pytest.approx(2.0)


def test_proposal_stop_and_floor():
    md = _market(_ramp(150.0, -0.01, 60))
    s = simulate_episode(_prop(stop_loss=149.80), md, Fixed(tp_r=None), CFG).summary
    assert s["stop_source"] == "proposal" and s["r_price"] == pytest.approx(0.21)
    s = simulate_episode(_prop(stop_loss=150.00), md, Fixed(tp_r=None), CFG).summary
    assert s["stop_source"] == "floored" and s["r_price"] == pytest.approx(0.025)
    s = simulate_episode(_prop(stop_loss=150.50), md, Fixed(tp_r=None), CFG).summary   # wrong side
    assert s["stop_source"] == "default"


def test_slippage_and_costs():
    md = _market(_ramp(150.0, -0.01, 40))
    s = simulate_episode(_prop(), md, Fixed(tp_r=None), BrokerConfig(min_stop_bp=0.0, slippage_pips=0.5)).summary
    assert s["entry_price"] == pytest.approx(150.015)
    assert s["net_r"] == pytest.approx((149.86 - 150.015) / 0.15)
    # costs: half spread + slippage on both fills = 2 x (0.01 + 0.005) price units
    assert s["cost_bp"] == pytest.approx(0.03 / 150.015 * 1e4)
    assert s["gross_bp"] == pytest.approx(s["net_bp"] + s["cost_bp"])


#!-- management
def test_trailing_stop():
    path = np.r_[_ramp(150.0, 0.01, 30), _ramp(150.30, -0.01, 30)]
    md = _market(path)
    ep = simulate_episode(_prop(), md, TrailOnly(trail="mid"), CFG)
    s = ep.summary
    assert s["exit_reason"] == "trail_stop"
    # best bid 150.29 -> trail 150.19, hit when the falling bid low reaches it
    assert s["net_r"] == pytest.approx((150.19 - 150.01) / 0.15)
    assert s["mfe_r"] == pytest.approx((150.29 - 150.01) / 0.15)
    assert s["giveback_r"] == pytest.approx((150.29 - 150.19) / 0.15)


def test_trail_does_not_rise_on_its_own_bar():
    """ A bar whose high would lift the trail above its own low must not stop out on that bar. """
    path = np.full(10, 150.0)
    high, low = path.copy(), path.copy()
    high[3], low[3] = 150.50, 149.95               # big range bar
    md = _market(path, high=high, low=low)
    ep = simulate_episode(_prop(), md, TrailOnly(trail="tight"), CFG)
    kinds = [f["kind"] for f in ep.fills]
    # tight trail 0.05 anchored at 149.99: level 149.94; bar 3 bid low 149.94 hits it, not 150.44
    assert ep.summary["net_r"] == pytest.approx((149.94 - 150.01) / 0.15)
    assert kinds[-1] == "trail_stop"


def test_partial_close_then_breakeven():
    cfg = BrokerConfig(min_stop_bp=0.0, slippage_pips=0.0, decision_minutes=5)
    path = np.r_[_ramp(150.0, 0.01, 30), _ramp(150.30, -0.01, 60)]
    md = _market(path)
    pol = Script({1: Action.CLOSE_HALF, 2: Action.STOP_BREAKEVEN})
    ep = simulate_episode(_prop(), md, pol, cfg)
    s = ep.summary
    assert [f["kind"] for f in ep.fills] == ["entry", "close_half", "stop"]
    half = ep.fills[1]
    assert half["fraction"] == pytest.approx(0.5) and half["price"] == pytest.approx(150.04)
    assert ep.fills[2]["price"] == pytest.approx(150.01)
    assert s["net_r"] == pytest.approx(0.5 * (150.04 - 150.01) / 0.15)
    # the policy saw the state at the previous close, executed at the next open
    assert pol.seen[1].price == pytest.approx(150.04) and pol.seen[1].fraction_open == 1.0
    assert pol.seen[3].fraction_open == 0.5 and pol.seen[3].stop_r == pytest.approx(0.0)


def test_invalid_actions_are_skipped_and_counted():
    cfg = BrokerConfig(min_stop_bp=0.0, slippage_pips=0.0, decision_minutes=5)
    md = _market(_ramp(150.0, -0.005, 25))           # below entry: breakeven can't be set
    ep = simulate_episode(_prop(), md, Script({1: Action.STOP_BREAKEVEN, 2: Action.CLOSE}), cfg)
    assert ep.summary["n_invalid"] == 1 and ep.summary["n_actions"] == 1
    assert [s["executed"] for s in ep.steps[:3]] == [True, False, True]
    assert ep.summary["exit_reason"] == "close"


def test_valid_actions_mask():
    st = TradeState(step=1, time_us=0, bars_held=1, side=1, entry_price=150.0, r_price=0.15, atr=0.1, price=150.2,
                    unrealized_r=1.3, realized_r=0.0, mfe_r=1.5, mae_r=0.1, stop_r=-1.0, fraction_open=1.0,
                    trail=1, take_profit_r=None, confidence=None, target_r=None, minutes_to_weekend=None)
    m = valid_actions(st, CFG)
    assert m[Action.CLOSE_HALF] and m[Action.STOP_BREAKEVEN] and m[Action.STOP_LOCK_1R]
    assert not m[Action.TRAIL_MID] and m[Action.TRAIL_WIDE]
    st2 = TradeState(**{**{f: getattr(st, f) for f in st.__slots__}, "fraction_open": 0.25, "unrealized_r": -0.2})
    m2 = valid_actions(st2, CFG)
    assert not m2[Action.CLOSE_HALF] and not m2[Action.STOP_BREAKEVEN] and not m2[Action.STOP_LOCK_1R]
    assert not valid_actions(st, BrokerConfig(partial_close=False))[Action.CLOSE_HALF]


#!-- forced exits and gates
def test_weekend_close_and_decline():
    fri = datetime(2024, 1, 12, 19, tzinfo=UTC)
    md = _market(np.full(120, 150.0), t0=fri)
    s = simulate_episode(_prop(t=fri), md, Fixed(tp_r=None), CFG).summary
    assert s["exit_reason"] == "weekend" and s["exit_time"] == int(fri.replace(hour=20).timestamp() * 1e6)
    assert s["net_r"] == pytest.approx(-0.02 / 0.15)
    late = fri.replace(hour=20, minute=30)
    s = simulate_episode(_prop(t=late), md, Fixed(tp_r=None), CFG).summary
    assert not s["accepted"] and s["decline_reason"] == "weekend"


def test_max_hold():
    cfg = BrokerConfig(min_stop_bp=0.0, slippage_pips=0.0, decision_minutes=5, max_hold_bars=3)
    s = simulate_episode(_prop(), _market(np.full(60, 150.0)), Fixed(tp_r=None), cfg).summary
    assert s["exit_reason"] == "max_hold" and s["minutes_held"] == 15 and s["bars_held"] == 3


def test_end_of_data():
    s = simulate_episode(_prop(), _market(np.full(30, 150.0)), Fixed(tp_r=None), CFG).summary
    assert s["exit_reason"] == "end_of_data"


def test_decline_and_gates():
    md = _market(np.full(30, 150.0))
    s = simulate_episode(_prop(), md, Script(decision=DECLINE), CFG).summary
    assert not s["accepted"] and s["decline_reason"] == "policy" and s["net_r"] == 0.0
    s = simulate_episode(_prop(t=T0 - timedelta(hours=20)), md, Fixed(), CFG).summary
    assert s["decline_reason"] == "no_atr"
    s = simulate_episode(_prop(t=T0 + timedelta(hours=3)), md, Fixed(), CFG).summary
    assert s["decline_reason"] == "no_quote"


def test_accept_half_scales_results():
    md = _market(_ramp(150.0, -0.01, 40))
    s = simulate_episode(_prop(), md, Script(decision=EntryDecision(0.5, None)), CFG).summary
    assert s["size"] == 0.5 and s["net_r"] == pytest.approx(-0.5)


#!-- many episodes
def test_run_policy_frames_and_random_walk_has_no_edge():
    md = MarketData.from_frames("EURJPY", random_walk_minutes(2021, 2021, seed=7))
    hrs = md.hours.filter(pl.col("time").dt.hour().is_in([9, 13]))
    t = hrs["time"] + timedelta(hours=1)
    rng = np.random.default_rng(0)
    props = pl.DataFrame({"time": t, "side": rng.choice([-1, 1], len(t)).astype(np.int8)}).with_columns(
        pl.lit("EURJPY").alias("symbol"), pl.lit(1.0).alias("size"), pl.lit("rw").alias("source_id"),
        pl.Series("proposal_id", [proposal_id("rw", "EURJPY", x) for x in t]))
    for pol in default_policies():
        res = run_policy(props, md, pol, BrokerConfig())
        e = res.episodes.filter(pl.col("accepted"))
        assert e.height > 400
        assert set(res.fills["kind"].unique()) <= {"entry", "stop", "trail_stop", "take_profit", "close",
                                                   "close_half", "weekend", "max_hold", "end_of_data"}
        # no edge before costs on a driftless walk: |mean gross| within 4 standard errors
        g = e["gross_bp"]
        assert abs(g.mean()) < 4 * g.std() / np.sqrt(g.len())
        assert (e["net_bp"] < e["gross_bp"]).all()
        assert res.steps.filter(pl.col("step") == 0).height == e.height


def test_policies_have_stable_names_and_hashes():
    names = [p.name for p in default_policies()]
    assert len(set(names)) == len(names)
    assert Fixed(tp_r=1.0, max_bars=48).name == "fixed[1R,48b]"
    assert TrailOnly().hash == TrailOnly(trail="mid").hash != TrailOnly(trail="wide").hash
    with pytest.raises(ValueError):
        TimeDecay(stages=((5, "wide"),))
    assert BreakevenTrail().name.startswith("breakeven_trail") and PartialTrail().name.startswith("partial_trail")


def test_broker_config_hash_and_checks():
    assert BrokerConfig().hash == BrokerConfig().hash != BrokerConfig(slippage_pips=0.3).hash
    with pytest.raises(ValueError):
        BrokerConfig(decision_minutes=7)


#!-- contract
def test_check_proposals():
    p = pl.DataFrame([_prop()]).drop("time").with_columns(pl.lit(T0).alias("time"))
    out = check_proposals(p)
    assert out.columns[:4] == ["proposal_id", "symbol", "side", "time"] and out["stop_loss"].null_count() == 1
    with pytest.raises(ProposalError):
        check_proposals(p.with_columns(pl.lit(0).alias("side")))
    with pytest.raises(ProposalError):
        check_proposals(pl.concat([p, p]))
    with pytest.raises(ProposalError):
        check_proposals(p.with_columns(pl.lit(1.5).alias("confidence")))
    with pytest.raises(ProposalError):
        check_proposals(p.drop("source_id"))


def test_absolute_stop_floor():
    """ A tiny ATR (a pegged currency) can't shrink R below min_stop_bp. """
    md = _market(_ramp(150.0, -0.01, 60))
    s = simulate_episode(_prop(stop_loss=150.00), md, Fixed(tp_r=None), BrokerConfig(slippage_pips=0.0)).summary
    assert s["stop_source"] == "floored" and s["r_price"] == pytest.approx(150.01 * 10e-4, rel=1e-9)
    s = simulate_episode(_prop(), md, Fixed(tp_r=None), BrokerConfig(slippage_pips=0.0, min_stop_bp=50)).summary
    assert s["stop_source"] == "default" and s["r_price"] == pytest.approx(150.01 * 50e-4, rel=1e-9)


#!-- holding over the weekend
def _weekend_market(sunday_open: float) -> tuple[MarketData, datetime]:
    """ Friday 19:00-20:59 flat at 150.00, then Sunday 22:00-22:59 opening at `sunday_open` (flat after). """
    fri = datetime(2024, 1, 12, 19, tzinfo=UTC)
    sun = datetime(2024, 1, 14, 22, tzinfo=UTC)
    t = [fri + timedelta(minutes=i) for i in range(120)] + [sun + timedelta(minutes=i) for i in range(60)]
    c = np.r_[np.full(120, 150.0), np.full(60, sunday_open)]
    m = minute_bars(t, c, open=c, high=c, low=c, spread=0.02)
    return MarketData.from_frames("EURJPY", m, _hours(fri)), fri


def test_weekend_gap_fills_the_stop_at_sundays_open():
    md, fri = _weekend_market(149.50)
    cfg = BrokerConfig(min_stop_bp=0.0, slippage_pips=0.0, flat_on_weekend=False)
    s = simulate_episode(_prop(t=fri), md, Fixed(tp_r=None), cfg).summary
    assert s["exit_reason"] == "stop" and s["weekends"] == 1
    assert s["exit_time"] == int(datetime(2024, 1, 14, 22, tzinfo=UTC).timestamp() * 1e6)
    assert s["net_r"] == pytest.approx((149.49 - 150.01) / 0.15)          # filled at the gap, not at 149.86


def test_position_carried_over_the_weekend():
    md, fri = _weekend_market(150.05)
    cfg = BrokerConfig(min_stop_bp=0.0, slippage_pips=0.0, flat_on_weekend=False)
    s = simulate_episode(_prop(t=fri), md, Fixed(tp_r=None), cfg).summary
    assert s["exit_reason"] == "end_of_data" and s["weekends"] == 1
    assert s["net_r"] == pytest.approx((150.04 - 150.01) / 0.15)
    flat = simulate_episode(_prop(t=fri), md, Fixed(tp_r=None), BrokerConfig(min_stop_bp=0.0, slippage_pips=0.0)).summary
    assert flat["exit_reason"] == "weekend" and flat["weekends"] == 0
    # proposals inside the weekend window are accepted when holding is allowed
    late = simulate_episode(_prop(t=fri.replace(hour=20, minute=30)), md, Fixed(tp_r=None), cfg).summary
    assert late["accepted"]
