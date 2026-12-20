#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager.broker`: the simulator one episode (one proposal) runs in

    res = run_policy(proposals, md, TrailOnly(), BrokerConfig())
    res.episodes      one row per proposal: accepted?, entry, exit, net R / bp, MFE / MAE, ...
    res.fills         every entry / exit / partial fill
    res.steps         every decision: state seen, action chosen, whether it was valid

How an episode runs
-------------------
1. **Gate.** A proposal inside the weekend window (Friday `weekend_close_hour` to Sunday
   `weekend_open_hour` UTC), with no ATR yet, or with no quote within `max_entry_delay_minutes`
   is declined by the broker. Otherwise `policy.entry(view)` decides: size 0 = decline.
2. **Entry.** Fill at the open of the first 1MIN bar at or after the proposal time: a long buys
   the ask, a short sells the bid, plus slippage. Initial stop = the proposal's stop if it's on
   the right side and at least `min_stop_atr` ATR away, else `default_stop_atr` x ATR.
   R = |entry - initial stop|. The stop is never closer than `min_stop_atr` ATR nor `min_stop_bp` bp.
3. **Decisions.** `policy.step(state)` is called once right after the fill and then at the first
   minute bar of every new `decision_minutes` clock period. It sees the state at the previous
   minute's close; its action executes at that minute's open.
4. **Between decisions** stops, trailing stops and the take-profit execute on 1MIN bars without
   the policy. A long exits on the bid, a short on the ask.
5. **Forced exits:** the weekend window (closed at the first bar inside it; only with
   `flat_on_weekend`), `max_hold_bars` decision periods, end of data.

Holding over the weekend (`flat_on_weekend=False`)
--------------------------------------------------
There are no bars from Friday's close to Sunday's open, so nothing executes in between.
The first minute after the weekend is checked like any other: if it opens through the
stop, the stop fills at that open (the real gap risk); a take-profit gapped past fills at
the open too. A trailing stop doesn't move over the weekend. `max_hold_bars` counts
decision periods with data, so a weekend counts as one period. Each episode records how
many weekends it was open over (`weekends`). Overnight swap / rollover isn't charged.

Execution rules (conservative where the bar can't tell)
-------------------------------------------------------
- Stop: triggers when the exit-side low reaches it; fills at the stop, or at the bar's open if
  the open is already through it (gap). Slippage on every market fill (entry, stop, close).
- Take-profit: a limit order: fills at the level, or at the open if the open gaps past it.
- Stop and take-profit in the same minute: the stop wins, unless the open already passed the TP.
- Trailing stop: anchored at the price when it's set, follows the best exit-side price of
  *earlier* minutes (a bar's own high never raises the stop that bar is checked against).
- With `stop_only_tightens`, the stop never moves away from price, and switching trail width
  keeps the level the old trail had reached.

Everything is computed in "signed price" space, s = side x price on the exit-side quote, so
one code path serves longs and shorts: for a short, s-high = -ask_low, s-low = -ask_high.
"""

#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import IntEnum
from typing import Any, Literal, Protocol

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field, model_validator

from fxtlake.core.hashing import content_hash

from .contract import check_proposals
from .market import US_PER_MIN, MarketData, weekend_mask

__all__ = [
    "Action", "TRAILS", "EntryDecision", "DECLINE", "BrokerConfig", "ProposalView", "TradeState", "Policy",
    "valid_actions", "Episode", "EpisodeSet", "simulate_episode", "run_policy", "minutes_to_weekend",
]

CONFIG_TYPE = "manager/BrokerConfig@1"


#!================================================================================(80)
#! actions + config
#!--------------------------------------------------------------------------------(80)
class Action(IntEnum):
    """ Management actions while a trade is open (the agent's action space). """
    HOLD = 0
    CLOSE = 1
    CLOSE_HALF = 2
    STOP_BREAKEVEN = 3
    TRAIL_TIGHT = 4
    TRAIL_MID = 5
    TRAIL_WIDE = 6
    STOP_LOCK_1R = 7


#: trail action -> index into BrokerConfig.trail_atr
TRAILS: dict[Action, int] = {Action.TRAIL_TIGHT: 0, Action.TRAIL_MID: 1, Action.TRAIL_WIDE: 2}
TRAIL_NAMES: tuple[str, ...] = ("tight", "mid", "wide")


@dataclass(frozen=True, slots=True)
class EntryDecision:
    """ What a policy says at entry.

        size: fraction of the proposal's size to take (0 = decline).
        take_profit: "proposal" = use the proposal's level (if any), a number = that many R, None = no TP.
    """
    size: float = 1.0
    take_profit: float | Literal["proposal"] | None = "proposal"


DECLINE = EntryDecision(0.0)


class BrokerConfig(BaseModel):
    """ How trades execute. Hashed: every number that changes results is in here. """
    model_config = ConfigDict(frozen=True, extra="forbid")

    #!-- clock
    decision_minutes: int = Field(60, ge=1, le=1440)
    max_hold_bars: int = Field(120, ge=1)
    max_entry_delay_minutes: int = Field(5, ge=0)

    #!-- risk scale
    atr_bars: int = Field(20, ge=1)
    #: ATR on bars of this many hours (1 / 4 / 24); match the source's bars (4 for a 4-hour Donchian)
    atr_hours: Literal[1, 4, 24] = 1
    default_stop_atr: float = Field(1.5, gt=0)
    min_stop_atr: float = Field(0.25, gt=0)
    #: absolute floor on the initial stop distance, in bp of the entry price. ATR collapses when a
    #: currency is pinned (EURCHF under the 1.20 floor: R ~ 2 bp), and R-multiples then explode
    min_stop_bp: float = Field(10.0, ge=0)
    #: trailing distances (ATR multiples) for TRAIL_TIGHT / MID / WIDE
    trail_atr: tuple[float, float, float] = (0.5, 1.0, 2.0)
    #: STOP_LOCK_1R moves the stop to entry + lock_r x R
    lock_r: float = Field(1.0, gt=0)

    #!-- broker features
    partial_close: bool = True
    min_fraction: float = Field(0.25, gt=0, le=1)
    stop_only_tightens: bool = True

    #!-- costs
    slippage_pips: float = Field(0.2, ge=0)
    commission_bp: float = Field(0.0, ge=0)

    #!-- weekend
    flat_on_weekend: bool = True
    weekend_close_hour: int = Field(20, ge=0, le=23)
    weekend_open_hour: int = Field(22, ge=0, le=23)

    @model_validator(mode="after")
    def _check(self) -> BrokerConfig:
        if 1440 % self.decision_minutes:
            raise ValueError("decision_minutes must divide a day (1440)")
        if any(x <= 0 for x in self.trail_atr):
            raise ValueError("trail_atr must be positive")
        if self.min_stop_atr > self.default_stop_atr:
            raise ValueError("min_stop_atr must be <= default_stop_atr")
        return self

    @property
    def hash(self) -> str:
        return content_hash(CONFIG_TYPE, self.model_dump(mode="json"))


#!================================================================================(80)
#! what a policy sees
#!--------------------------------------------------------------------------------(80)
@dataclass(frozen=True, slots=True)
class ProposalView:
    """ The proposal plus what the broker knows at its time (for EntryDecision). """
    proposal_id: str
    symbol: str
    side: int
    time: datetime
    size: float
    source_id: str
    confidence: float | None
    stop_loss: float | None
    take_profit: float | None
    target_price: float | None
    atr: float
    price: float                  # exit-side quote at the proposal time (bid for a long, ask for a short)
    minutes_to_weekend: float | None


@dataclass(frozen=True, slots=True)
class TradeState:
    """ The open trade at a decision point. Prices relative to entry are in R. """
    step: int                     # 0 = right after the fill
    time_us: int                  # decision time (the open of the bar the action executes at)
    bars_held: int                # decision periods completed since entry
    side: int
    entry_price: float
    r_price: float                # R in price units
    atr: float                    # ATR at entry (price units)
    price: float                  # exit-side quote the state was read at
    unrealized_r: float           # open part, per unit of the original position
    realized_r: float             # closed parts so far, per unit of the original position
    mfe_r: float                  # max favorable excursion so far (>= 0)
    mae_r: float                  # max adverse excursion so far (>= 0)
    stop_r: float                 # effective stop relative to entry: -1 at the start, 0 at breakeven
    fraction_open: float
    trail: int                    # -1 none, else index into trail_atr
    take_profit_r: float | None
    confidence: float | None
    target_r: float | None        # distance from entry to the proposal's target, in R (signed)
    minutes_to_weekend: float | None

    @property
    def total_r(self) -> float:
        return self.realized_r + self.unrealized_r


class Policy(Protocol):
    """ Anything with a name, an entry decision and a per-step action. Rule policies and
        (later) trained agents share this interface. """
    name: str

    def entry(self, view: ProposalView) -> EntryDecision: ...

    def step(self, state: TradeState) -> Action: ...


def valid_actions(state: TradeState, cfg: BrokerConfig) -> np.ndarray:
    """ Mask over Action (True = valid), judged at the state's price. The broker checks again at the
        execution price; an action that's invalid there is skipped and counted. """
    m = np.ones(len(Action), dtype=bool)
    m[Action.CLOSE_HALF] = cfg.partial_close and state.fraction_open * 0.5 >= cfg.min_fraction - 1e-12
    tight = cfg.stop_only_tightens
    m[Action.STOP_BREAKEVEN] = state.unrealized_r > 0 and (not tight or state.stop_r < 0)
    m[Action.STOP_LOCK_1R] = state.unrealized_r > cfg.lock_r and (not tight or state.stop_r < cfg.lock_r)
    for a, i in TRAILS.items():
        m[a] = state.trail != i
    return m


def minutes_to_weekend(t_us: int, close_hour: int) -> float:
    """ Minutes from t to the next Friday `close_hour`:00 UTC (0 inside the window). """
    mow = ((t_us // US_PER_MIN) + 3 * 1440) % (7 * 1440)
    lo = 4 * 1440 + close_hour * 60
    return float((lo - mow) % (7 * 1440)) if mow < lo else 0.0


#!================================================================================(80)
#! results
#!--------------------------------------------------------------------------------(80)
@dataclass
class Episode:
    summary: dict[str, Any]
    fills: list[dict[str, Any]] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)


EPISODE_SCHEMA: dict[str, pl.DataType] = {
    "episode_id": pl.String(), "proposal_id": pl.String(), "symbol": pl.String(), "side": pl.Int8(),
    "source_id": pl.String(), "policy": pl.String(), "time": pl.Datetime("us", "UTC"),
    "accepted": pl.Boolean(), "decline_reason": pl.String(), "size": pl.Float64(),
    "entry_time": pl.Datetime("us", "UTC"), "entry_price": pl.Float64(), "stop_price": pl.Float64(),
    "stop_source": pl.String(), "r_price": pl.Float64(), "atr": pl.Float64(), "take_profit": pl.Float64(),
    "exit_time": pl.Datetime("us", "UTC"), "exit_reason": pl.String(), "bars_held": pl.Int32(),
    "minutes_held": pl.Float64(), "n_fills": pl.Int32(), "n_actions": pl.Int32(), "n_invalid": pl.Int32(),
    "net_r": pl.Float64(), "net_bp": pl.Float64(), "gross_bp": pl.Float64(), "cost_bp": pl.Float64(),
    "mfe_r": pl.Float64(), "mae_r": pl.Float64(), "giveback_r": pl.Float64(), "weekends": pl.Int32(),
}
FILL_SCHEMA: dict[str, pl.DataType] = {
    "episode_id": pl.String(), "policy": pl.String(), "time": pl.Datetime("us", "UTC"), "kind": pl.String(),
    "fraction": pl.Float64(), "price": pl.Float64(), "r": pl.Float64(),
}
STEP_SCHEMA: dict[str, pl.DataType] = {
    "episode_id": pl.String(), "policy": pl.String(), "step": pl.Int32(), "time": pl.Datetime("us", "UTC"),
    "bars_held": pl.Int32(), "action": pl.String(), "executed": pl.Boolean(), "unrealized_r": pl.Float64(),
    "realized_r": pl.Float64(), "stop_r": pl.Float64(), "fraction_open": pl.Float64(), "mfe_r": pl.Float64(),
}


def _frame(rows: list[dict[str, Any]], schema: dict[str, pl.DataType]) -> pl.DataFrame:
    if not rows:
        return pl.DataFrame(schema=schema)
    times = [c for c, t in schema.items() if isinstance(t, pl.Datetime)]
    raw = {c: (pl.Int64() if c in times else t) for c, t in schema.items()}
    df = pl.DataFrame(rows, schema=raw, orient="row")
    return df.with_columns(pl.from_epoch(pl.col(c), time_unit="us").dt.replace_time_zone("UTC") for c in times)


@dataclass
class EpisodeSet:
    episodes: pl.DataFrame
    fills: pl.DataFrame
    steps: pl.DataFrame

    @classmethod
    def from_episodes(cls, eps: list[Episode]) -> EpisodeSet:
        return cls(
            _frame([e.summary for e in eps], EPISODE_SCHEMA),
            _frame([f for e in eps for f in e.fills], FILL_SCHEMA),
            _frame([s for e in eps for s in e.steps], STEP_SCHEMA),
        )

    @classmethod
    def concat(cls, sets: list[EpisodeSet]) -> EpisodeSet:
        return cls(*(pl.concat([getattr(s, a) for s in sets], how="vertical")
                     for a in ("episodes", "fills", "steps")))


#!================================================================================(80)
#! one episode
#!--------------------------------------------------------------------------------(80)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _us(t: Any) -> int:
    """ Epoch microseconds (exact). Naive datetimes are taken as UTC. """
    if isinstance(t, datetime):
        t = t if t.tzinfo else t.replace(tzinfo=UTC)
        return (t - _EPOCH) // timedelta(microseconds=1)
    return int(t)


def _opt(v: Any) -> float | None:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)


class _Run:
    """ State of one accepted episode while it runs (s-space throughout). """

    def __init__(self, md: MarketData, cfg: BrokerConfig, policy: Policy, prop: Mapping[str, Any],
                 i0: int, atr: float, decision: EntryDecision, record_steps: bool) -> None:
        self.cfg, self.policy, self.prop, self.atr = cfg, policy, prop, atr
        self.side = side = int(prop["side"])
        self.eid = str(prop["proposal_id"])
        self.record_steps = record_steps
        self.slip = cfg.slippage_pips * md.pip

        #!-- window: enough minutes for max_hold periods plus weekends and holidays
        horizon = (cfg.max_hold_bars + 1) * cfg.decision_minutes * US_PER_MIN * 3 + 4 * 1440 * US_PER_MIN
        j = int(np.searchsorted(md.t, md.t[i0] + horizon, side="left"))
        self.reaches_end = j >= len(md.t)
        w = slice(i0, j)
        self.t = md.t[w]
        if side > 0:
            self.o, self.h, self.l, self.c = md.bid_open[w], md.bid_high[w], md.bid_low[w], md.bid_close[w]
        else:
            self.o, self.h, self.l, self.c = -md.ask_open[w], -md.ask_low[w], -md.ask_high[w], -md.ask_close[w]
        self.half_spread = (md.ask_open[w] - md.bid_open[w]) / 2
        self.blocked = md.blocked(cfg.weekend_close_hour, cfg.weekend_open_hour)[w] if cfg.flat_on_weekend else None

        #!-- entry
        entry = (md.ask_open[i0] + self.slip) if side > 0 else (md.bid_open[i0] - self.slip)
        self.entry_price = float(entry)
        self.s_entry = side * entry
        sl = _opt(prop.get("stop_loss"))
        dist = side * (entry - sl) if sl is not None else -1.0
        floor = max(cfg.min_stop_atr * atr, cfg.min_stop_bp * 1e-4 * entry)
        if sl is None or dist <= 0:
            stop, src = entry - side * max(cfg.default_stop_atr * atr, floor), "default"
        elif dist < floor:
            stop, src = entry - side * floor, "floored"
        else:
            stop, src = sl, "proposal"
        self.stop_price, self.stop_source = float(stop), src
        self.R = side * (entry - stop)
        self.s_stop = side * stop

        tp: float | None = None
        if decision.take_profit == "proposal":
            ptp = _opt(prop.get("take_profit"))
            tp = ptp if ptp is not None and side * (ptp - entry) > 0 else None
        elif decision.take_profit is not None:
            tp = entry + side * float(decision.take_profit) * self.R
        self.tp_price = tp
        self.s_tp = side * tp if tp is not None else math.inf
        tgt = _opt(prop.get("target_price"))
        self.target_r = side * (tgt - entry) / self.R if tgt is not None else None
        self.confidence = _opt(prop.get("confidence"))

        #!-- running state
        self.size = float(decision.size)
        self.fraction = 1.0
        self.realized = 0.0                 # sum of fraction x (s_fill - s_entry)
        self.cost = (self.half_spread[0] + self.slip)
        self.trail = -1
        self.trail_best = -math.inf
        self.best = self.worst = float(self.o[0])
        self.n_actions = self.n_invalid = 0
        self.bars_held = 0
        self.exit_reason: str | None = None
        self.exit_k = 0
        self.fills: list[dict[str, Any]] = [self._fill_row(0, "entry", 1.0, self.entry_price, 0.0)]
        self.steps: list[dict[str, Any]] = []

    #!-- helpers
    def _fill_row(self, k: int, kind: str, frac: float, price: float, r: float) -> dict[str, Any]:
        return {"episode_id": self.eid, "policy": self.policy.name, "time": int(self.t[k]), "kind": kind,
                "fraction": frac, "price": price, "r": r}

    def trail_dist(self, i: int | None = None) -> float:
        return self.cfg.trail_atr[self.trail if i is None else i] * self.atr

    def eff_stop(self) -> float:
        if self.trail < 0:
            return self.s_stop
        return max(self.s_stop, self.trail_best - self.trail_dist())

    def close(self, k: int, s_fill: float, frac: float, kind: str, market: bool) -> None:
        frac = min(frac, self.fraction)
        self.realized += frac * (s_fill - self.s_entry)
        self.fraction -= frac
        if self.fraction < 1e-12:
            self.fraction = 0.0
        self.cost += frac * (self.half_spread[k] + (self.slip if market else 0.0))
        self.best, self.worst = max(self.best, s_fill), min(self.worst, s_fill)
        self.fills.append(self._fill_row(k, kind, frac, float(self.side * s_fill), (s_fill - self.s_entry) / self.R))
        if self.fraction == 0.0:
            self.exit_reason, self.exit_k = kind, k

    def state(self, k: int, price_s: float, step: int) -> TradeState:
        R = self.R
        return TradeState(
            step=step, time_us=int(self.t[k]), bars_held=self.bars_held, side=self.side,
            entry_price=self.entry_price, r_price=R, atr=self.atr, price=float(self.side * price_s),
            unrealized_r=self.fraction * (price_s - self.s_entry) / R, realized_r=self.realized / R,
            mfe_r=max(0.0, (self.best - self.s_entry) / R), mae_r=max(0.0, (self.s_entry - self.worst) / R),
            stop_r=(self.eff_stop() - self.s_entry) / R, fraction_open=self.fraction, trail=self.trail,
            take_profit_r=(self.s_tp - self.s_entry) / R if math.isfinite(self.s_tp) else None,
            confidence=self.confidence, target_r=self.target_r,
            minutes_to_weekend=minutes_to_weekend(int(self.t[k]), self.cfg.weekend_close_hour),
        )

    #!-- decisions
    def decide(self, k: int, price_s: float, step: int) -> None:
        st = self.state(k, price_s, step)
        a = Action(self.policy.step(st))
        ok = self.apply(a, k)
        if a != Action.HOLD:
            self.n_actions += ok
            self.n_invalid += not ok
        if self.record_steps:
            self.steps.append({
                "episode_id": self.eid, "policy": self.policy.name, "step": step, "time": int(self.t[k]),
                "bars_held": self.bars_held, "action": a.name, "executed": ok, "unrealized_r": st.unrealized_r,
                "realized_r": st.realized_r, "stop_r": st.stop_r, "fraction_open": st.fraction_open,
                "mfe_r": st.mfe_r,
            })

    def apply(self, a: Action, k: int) -> bool:
        """ Execute `a` at the open of minute k. False = not valid there (nothing happens). """
        cfg, o = self.cfg, float(self.o[k])
        if a == Action.HOLD:
            return True
        if a == Action.CLOSE:
            self.close(k, o - self.slip, self.fraction, "close", market=True)
            return True
        if a == Action.CLOSE_HALF:
            half = self.fraction * 0.5
            if not cfg.partial_close or half < cfg.min_fraction - 1e-12:
                return False
            self.close(k, o - self.slip, half, "close_half", market=True)
            return True
        if a in (Action.STOP_BREAKEVEN, Action.STOP_LOCK_1R):
            level = self.s_entry + (0.0 if a == Action.STOP_BREAKEVEN else cfg.lock_r * self.R)
            if o <= level or (cfg.stop_only_tightens and level <= self.eff_stop()):
                return False
            self.s_stop = max(self.s_stop, level) if cfg.stop_only_tightens else level
            return True
        if a in TRAILS:
            i = TRAILS[a]
            if self.trail == i:
                return False
            if self.trail >= 0 and cfg.stop_only_tightens:
                self.s_stop = self.eff_stop()       # keep what the old trail had reached
            self.trail, self.trail_best = i, o
            return True
        raise ValueError(f"unknown action {a!r}")

    #!-- execution between decisions
    def scan(self, a: int, b: int) -> bool:
        """ Minutes a..b-1: stops, take-profit, weekend. True if the trade closed. """
        hs, ls, os_ = self.h[a:b], self.l[a:b], self.o[a:b]
        if self.trail >= 0:
            prev = np.maximum.accumulate(np.concatenate(([self.trail_best], hs[:-1])))
            trail_lvl = prev - self.trail_dist()
            stop_k = np.maximum(self.s_stop, trail_lvl)
        else:
            trail_lvl = None
            stop_k = np.full(len(hs), self.s_stop)
        hit_stop = ls <= stop_k
        hit_tp = hs >= self.s_tp
        blk = self.blocked[a:b] if self.blocked is not None else np.zeros(len(hs), dtype=bool)
        ev = hit_stop | hit_tp | blk
        if not ev.any():
            self._track(hs, ls)
            return False
        k = int(np.argmax(ev))
        if k:
            self._track(hs[:k], ls[:k])
        K = a + k
        if blk[k]:
            self.close(K, float(os_[k]) - self.slip, self.fraction, "weekend", market=True)
            return True
        sk = float(stop_k[k])
        stop_kind = "trail_stop" if trail_lvl is not None and trail_lvl[k] > self.s_stop else "stop"
        if os_[k] <= sk:
            self.close(K, float(os_[k]) - self.slip, self.fraction, stop_kind, market=True)
        elif hit_tp[k] and os_[k] >= self.s_tp:
            self.close(K, float(os_[k]), self.fraction, "take_profit", market=False)
        elif hit_stop[k]:
            self.close(K, sk - self.slip, self.fraction, stop_kind, market=True)
        else:
            self.close(K, self.s_tp, self.fraction, "take_profit", market=False)
        return True

    def _track(self, hs: np.ndarray, ls: np.ndarray) -> None:
        if len(hs):
            hmax = float(hs.max())
            self.best = max(self.best, hmax)
            self.worst = min(self.worst, float(ls.min()))
            if self.trail >= 0:
                self.trail_best = max(self.trail_best, hmax)

    #!-- the loop
    def run(self) -> None:
        cfg, n = self.cfg, len(self.t)
        period = cfg.decision_minutes * US_PER_MIN
        bnd = self.t // period
        cuts = (np.flatnonzero(np.diff(bnd) != 0) + 1).tolist() + [n]

        self.decide(0, float(self.o[0]), 0)
        a = 0
        for step, b in enumerate(cuts, start=1):
            if self.fraction == 0.0:
                return
            if self.scan(a, b):
                return
            if b >= n:
                reason = "end_of_data" if self.reaches_end else "horizon"
                self.close(n - 1, float(self.c[n - 1]) - self.slip, self.fraction, reason, market=True)
                return
            self.bars_held += 1
            if self.bars_held >= cfg.max_hold_bars:
                self.close(b, float(self.o[b]) - self.slip, self.fraction, "max_hold", market=True)
                return
            self.decide(b, float(self.c[b - 1]), step)
            a = b

    def summary(self, base: dict[str, Any]) -> dict[str, Any]:
        comm = self.cfg.commission_bp / 1e4 * self.entry_price
        net = self.realized - comm
        R, px, size = self.R, self.entry_price, self.size
        mfe = max(0.0, (self.best - self.s_entry) / R)
        return base | {
            "accepted": True, "size": size,
            "entry_time": int(self.t[0]), "entry_price": self.entry_price, "stop_price": self.stop_price,
            "stop_source": self.stop_source, "r_price": R, "atr": self.atr, "take_profit": self.tp_price,
            "exit_time": int(self.t[self.exit_k]), "exit_reason": self.exit_reason, "bars_held": self.bars_held,
            "minutes_held": (self.t[self.exit_k] - self.t[0]) / US_PER_MIN, "n_fills": len(self.fills),
            "n_actions": self.n_actions, "n_invalid": self.n_invalid,
            "net_r": size * net / R, "net_bp": size * net / px * 1e4,
            "gross_bp": size * (net + self.cost + comm) / px * 1e4, "cost_bp": size * (self.cost + comm) / px * 1e4,
            "mfe_r": mfe, "mae_r": max(0.0, (self.s_entry - self.worst) / R), "giveback_r": mfe - self.realized / R,
            # weekends the position was open over: gaps of more than a day between consecutive minute bars
            "weekends": int((np.diff(self.t[: self.exit_k + 1]) > 1440 * US_PER_MIN).sum()),
        }


def simulate_episode(prop: Mapping[str, Any], md: MarketData, policy: Policy, cfg: BrokerConfig, *,
                     record_steps: bool = True) -> Episode:
    """ Run one proposal through `policy`. `prop` is one row of a proposals table (as a dict). """
    t_us = _us(prop["time"])
    side = int(prop["side"])
    base: dict[str, Any] = {
        "episode_id": str(prop["proposal_id"]), "proposal_id": str(prop["proposal_id"]), "symbol": md.symbol,
        "side": side, "source_id": prop["source_id"], "policy": policy.name, "time": t_us,
    }
    declined = {c: None for c in EPISODE_SCHEMA if c not in base} | {
        "accepted": False, "size": 0.0, "n_fills": 0, "n_actions": 0, "n_invalid": 0, "bars_held": 0, "weekends": 0,
        "net_r": 0.0, "net_bp": 0.0, "gross_bp": 0.0, "cost_bp": 0.0,
    }

    def decline(reason: str, atr: float | None = None) -> Episode:
        return Episode(base | declined | {"decline_reason": reason, "atr": atr})

    if str(prop["symbol"]).upper() != md.symbol:
        raise ValueError(f"proposal {prop['proposal_id']} is for {prop['symbol']}, market data is {md.symbol}")
    if cfg.flat_on_weekend and weekend_mask(np.array([t_us]), cfg.weekend_close_hour, cfg.weekend_open_hour)[0]:
        return decline("weekend")
    atr = md.atr_at(t_us, cfg.atr_bars, cfg.atr_hours)
    if not math.isfinite(atr) or atr <= 0:
        return decline("no_atr")
    i0 = md.first_minute(t_us)
    if i0 is None or md.t[i0] - t_us > cfg.max_entry_delay_minutes * US_PER_MIN:
        return decline("no_quote", atr)
    if cfg.flat_on_weekend and md.blocked(cfg.weekend_close_hour, cfg.weekend_open_hour)[i0]:
        return decline("weekend", atr)

    view = ProposalView(
        proposal_id=str(prop["proposal_id"]), symbol=md.symbol, side=side, time=prop["time"],
        size=float(prop["size"]), source_id=str(prop["source_id"]), confidence=_opt(prop.get("confidence")),
        stop_loss=_opt(prop.get("stop_loss")), take_profit=_opt(prop.get("take_profit")),
        target_price=_opt(prop.get("target_price")), atr=atr,
        price=float(md.bid_open[i0] if side > 0 else md.ask_open[i0]),
        minutes_to_weekend=minutes_to_weekend(t_us, cfg.weekend_close_hour),
    )
    dec = policy.entry(view)
    if dec.size <= 0:
        return decline("policy", atr)
    dec = EntryDecision(dec.size * float(prop["size"]), dec.take_profit)
    run = _Run(md, cfg, policy, prop, i0, atr, dec, record_steps)
    run.run()
    return Episode(run.summary(base | {"decline_reason": None}), run.fills, run.steps)


#!================================================================================(80)
#! many episodes
#!--------------------------------------------------------------------------------(80)
def run_policy(proposals: pl.DataFrame, market: MarketData | Mapping[str, MarketData], policy: Policy,
               cfg: BrokerConfig, *, record_steps: bool = True) -> EpisodeSet:
    """ Every proposal through `policy`, independently (no position cap: overlapping trades are
        allowed, as in the v3 backtest). `market` is one MarketData or {symbol: MarketData}. """
    props = check_proposals(proposals)
    mds = {market.symbol: market} if isinstance(market, MarketData) else {k.upper(): v for k, v in market.items()}
    missing = sorted(set(props["symbol"].unique().to_list()) - set(mds))
    if missing:
        raise ValueError(f"no market data for {missing}")
    eps = [simulate_episode(row, mds[row["symbol"]], policy, cfg, record_steps=record_steps)
           for row in props.iter_rows(named=True)]
    return EpisodeSet.from_episodes(eps)
