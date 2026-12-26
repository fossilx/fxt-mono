"""Random markets, tick by tick. What the engine makes of the bars alone must be what the ticks did,
except where it says that it can't know; and with ticks it must always be right."""

import random

import pytest
from helpers import MIN, SPREAD, bar, ticks_of

from fxtreplay.trading import AccountSpec, EntryType, Reason, Side, TradeEngine
from helpers import EURUSD


def market(rng, minutes):
    """Minutes of bid prices, with a gap now and then."""
    price, out = 1.1000, []
    for _ in range(minutes):
        if rng.random() < 0.15:
            price += rng.choice((-1, 1)) * rng.uniform(0.0005, 0.0025)
        path = []
        for _ in range(rng.randint(1, 12)):
            path.append(round(price, 5))
            price += rng.gauss(0, 0.0005)
        out.append(path)
        price = path[-1]
    return out


def truth(paths, side, type, level, stop, target, trail):
    """A plain, separate simulation: (entry price, exit price, reason). Levels count at their own price,
    except on a bar's first tick, where the market opened past them."""
    s, entry = side.sign, None
    for path in paths:
        for n, bid in enumerate(path):
            ask = round(bid + SPREAD, 5)
            into, out = (ask, bid) if s > 0 else (bid, ask)
            if entry is None:
                past = (level - into) * s if type is EntryType.LIMIT else (into - level) * s
                if past >= -1e-9:
                    entry = into if n == 0 else level
                    if trail:
                        first = round(entry - s * SPREAD - s * trail, 5)
                        stop = first if stop is None else s * max(s * stop, s * first)
                    out = round(entry - s * SPREAD, 6)          # the price it could close at right away
                    if stop is not None and s * out <= s * stop:
                        return entry, out, Reason.STOP
                    if target is not None and s * out >= s * target:
                        return entry, out, Reason.TARGET
                    out = bid if s > 0 else ask                 # then the price goes on to where this tick is
                    n = 1
                else:
                    continue
            if stop is not None and s * out <= s * stop + 1e-9:
                return entry, (out if n == 0 else stop), Reason.STOP
            if target is not None and s * out >= s * target - 1e-9:
                return entry, (out if n == 0 else target), Reason.TARGET
            if trail:
                stop = s * max(s * stop, s * round(out - s * trail, 5))
    return entry, None, None


def play(paths, setup, with_ticks):
    side, type, level, stop, target, trail = setup
    engine = TradeEngine(AccountSpec(), [EURUSD],
                         ticks=(lambda _s, start, _e: ticks_of(start // MIN, *paths[start // MIN])) if with_ticks else None)
    for n, p in enumerate(paths):
        b = bar(n, p[0], max(p), min(p), p[-1])
        engine.advance(b.end, [b])
        if n == 0:
            engine.place_order("EURUSD", side, type, 1_000, level, stop=stop, target=target, trail=trail)
    trades = engine.closed_trades + engine.open_trades
    if not trades:
        return (None, None, None), False
    [t] = trades
    c = t.closes[0] if t.closes else None
    return (t.price, c and c.price, c and c.reason), t.ambiguous


@pytest.mark.parametrize("trailing", [False, True])
def test_bars_agree_with_ticks(trailing):
    rng = random.Random(7)
    sure = unsure = 0
    for _ in range(4000):
        paths = market(rng, 12)
        side, type = rng.choice(list(Side)), rng.choice(list(EntryType))
        s = side.sign
        into = paths[0][-1] + (SPREAD if s > 0 else 0)
        away = rng.uniform(0.0002, 0.002) * (-s if type is EntryType.LIMIT else s)
        level = round(into + away, 5)
        stop = round(level - s * rng.uniform(0.0005, 0.003), 5) if rng.random() < 0.8 else None
        target = round(level + s * rng.uniform(0.0005, 0.003), 5) if rng.random() < 0.8 else None
        trail = round(rng.uniform(0.0006, 0.003), 5) if trailing else None
        setup = side, type, level, stop, target, trail
        expected = pytest.approx(truth(paths[1:], *setup))

        got, flagged = play(paths, setup, with_ticks=True)
        assert got == expected and not flagged, setup
        got, flagged = play(paths, setup, with_ticks=False)
        if flagged:
            unsure += 1
        else:
            sure += 1
            assert got == expected, setup
    assert sure > 1500 and unsure > 50                    # both really happened
