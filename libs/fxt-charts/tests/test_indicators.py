import numpy as np
import pytest

from fxtcharts import indicators
from fxtcharts.indicators.base import warmup
from fxtcharts.service import ChartService

IDS = [c["id"] for c in indicators.catalog()]


@pytest.fixture
def bars(feed):
    return feed.bars("EURUSD", "60", limit=600)


def slow_wilder_rsi(x, n):
    up = [max(b - a, 0) for a, b in zip(x, x[1:])]
    down = [max(a - b, 0) for a, b in zip(x, x[1:])]
    u, d, out = sum(up[:n]) / n, sum(down[:n]) / n, []
    out.append(100 - 100 / (1 + u / d))
    for a, b in zip(up[n:], down[n:]):
        u, d = (u * (n - 1) + a) / n, (d * (n - 1) + b) / n
        out.append(100 - 100 / (1 + u / d))
    return out


def test_against_plain_definitions(bars):
    c = bars.close.tolist()
    bb = indicators.run("bbands", {"length": 20, "mult": 2.5}, bars)
    window = np.array(c[-20:])
    assert bb["basis"][-1] == pytest.approx(sum(window) / 20)
    assert bb["upper"][-1] == pytest.approx(window.mean() + 2.5 * window.std())
    assert np.isnan(bb["basis"][18]) and not np.isnan(bb["basis"][19])
    np.testing.assert_allclose(indicators.run("rsi", {}, bars)["rsi"][14:], slow_wilder_rsi(c, 14))

    e = sum(c[:50]) / 50
    for v in c[50:]:
        e = v * 2 / 51 + e * 49 / 51
    assert indicators.run("ema", {"length": 50}, bars)["ma"][-1] == pytest.approx(e)
    m = indicators.run("macd", {}, bars)
    np.testing.assert_allclose(m["hist"][40:], (m["macd"] - m["signal"])[40:])


@pytest.mark.parametrize("id", IDS)
def test_only_uses_the_past(bars, id):
    whole = indicators.run(id, {}, bars)
    part = indicators.run(id, {}, bars[slice(0, 400)])
    for key, values in part.items():
        np.testing.assert_allclose(values, whole[key][:400], rtol=1e-12, err_msg=key)


@pytest.mark.parametrize("id", IDS)
def test_short_input(bars, id):
    for n in (0, 1, 5):
        assert all(len(v) == n for v in indicators.run(id, {}, bars[slice(0, n)]).values())


@pytest.mark.parametrize("id", IDS)
def test_update_matches_a_full_answer(feed, id):
    svc = ChartService(feed)
    start = int(feed.bars("EURUSD", "240", limit=300).time[0]) * 1000
    ask = dict(id=id, symbol="EURUSD", tf="240", params={}, start=start)
    first = svc.indicator(**ask, end=feed.cursor * 1000)
    held = {k: dict(zip(first["time"], v)) for k, v in first["values"].items()}
    assert len(first["time"]) == 300 and None not in first["values"][next(iter(held))]      # warmed up
    for _ in range(30):
        since = max(held[next(iter(held))])
        feed.step("60")
        new = svc.indicator(**ask, end=feed.cursor * 1000, since=since)
        assert len(new["time"]) <= 2
        for k, v in new["values"].items():
            held[k].update(zip(new["time"], v))
    full = svc.indicator(**ask, end=feed.cursor * 1000)
    assert {k: list(v.values()) for k, v in held.items()} == full["values"]


def test_long_warmup_makes_the_start_not_matter(feed):
    svc = ChartService(feed)
    t = feed.bars("EURUSD", "60", limit=2000).time * 1000
    for id in ("ema", "rsi", "atr", "macd"):
        a = svc.indicator(id, "EURUSD", "60", {}, int(t[0]), int(t[-1]))
        b = svc.indicator(id, "EURUSD", "60", {}, int(t[1500]), int(t[-1]))
        for k in a["values"]:
            np.testing.assert_allclose(a["values"][k][1500:], b["values"][k], rtol=1e-5, atol=1e-8)


def test_bad_parameters_fall_back(bars):
    np.testing.assert_array_equal(indicators.run("sma", {"length": -4, "junk": 1}, bars)["ma"],
                                  indicators.run("sma", {}, bars)["ma"])
    assert warmup("sma", {"length": "x"}) == 20


@pytest.mark.parametrize("indicator_id", IDS)
def test_bundled_ones_pass_the_check(indicator_id):
    indicators.check(indicators.get(indicator_id))


def test_added_ones_are_replaced_as_a_set(bars):
    def make(name):
        class Mine(indicators.Indicator):
            id = title = short = name
            plots = (indicators.Plot("a", "A", "#ffffff"),)
            compute = staticmethod(lambda bars, p: {"a": [float("inf")] * len(bars)})
        return Mine

    indicators.set_added([make("one"), make("two")])
    indicators.set_added([make("two")])
    assert [c["id"] for c in indicators.catalog() if c["added"]] == ["two"]
    assert np.isinf(indicators.run("two", {}, bars)["a"]).all()
    indicators.set_added([])
    assert [c["id"] for c in indicators.catalog()] == IDS


def test_register_checks_names():
    with pytest.raises(ValueError, match="nope"):
        @indicators.register
        class Bad(indicators.Indicator):
            id, title, short = "bad", "Bad", "Bad"
            plots = (indicators.Plot("a", "A", "$nope"),)
    assert "bad" not in [c["id"] for c in indicators.catalog()]
