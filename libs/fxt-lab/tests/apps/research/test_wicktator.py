""" research project manual/p05_wicktator: export parsing, call extraction, both tests on synthetic bars. """
from __future__ import annotations

import zipfile
from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fxtlab.manager.market import MarketData, hourly_from_minutes
from fxtlab.manager.testing import minute_bars
from fxtlab.apps.research.manual.p05_wicktator import PROJECT, results_dir
from fxtlab.apps.research.manual.p05_wicktator.calls import (
    bias_of, index_calls, index_currency, pair_setups, side_of,
)
from fxtlab.apps.research.manual.p05_wicktator.config import WickConfig
from fxtlab.apps.research.manual.p05_wicktator.export import export_hash, parse_page, read_site
from fxtlab.apps.research.manual.p05_wicktator.study import (
    WickResults, permutation_p, random_sides, signed_moves, study_from_data, study_years, trigger_proposals,
)

T0 = datetime(2021, 7, 5, tzinfo=UTC)          # a Monday


#!-- a tiny tg-archive page
def _msg(mid: int, when: str, text: str, media: str = "") -> str:
    m = f'<div class="media"><a href="media/{media}">x</a></div>' if media else ""
    return (f'<li class="message type-message" id="{mid}"><div class="meta">'
            f'<a class="username" href="#">Wick</a><span class="date">{when}</span></div>'
            f'<div class="text">{text}</div>{m}</li>\n')


PAGE = ('<ul class="messages">\n<li class="day"><span>5 Jul 2021</span></li>\n'
        + _msg(1, "09:35 AM, 05 Jul 2021", '<a href="https://uk.tradingview.com/chart/EURJPY/sG1H0Ubk-VIP-EURJPY-SHORT/">'
               'https://uk.tradingview.com/chart/EURJPY/sG1H0Ubk-VIP-EURJPY-SHORT/</a>')
        + _msg(2, "10:00 AM, 05 Jul 2021", "Entry: Rejection of structure<br>Stoploss: Above structure", "12.jpg")
        + _msg(3, "11:00 AM, 05 Jul 2021", "https://www.tradingview.com/chart/JPYWCU/ndMZFasQ-VIP-JPY-INDEX-BULLISH/")
        + _msg(4, "01:00 PM, 06 Jul 2021", "repost https://www.tradingview.com/chart/EURJPY/sG1H0Ubk-VIP-EURJPY-SHORT/ "
               "and https://www.tradingview.com/chart/6S1!/AbCdEf12-CHF-Index-Bearish-New-Index/ "
               "and https://www.tradingview.com/chart/AUDUSD/Zz99Yy88-AUDUSD-How-To-Trade-This-Channel/ "
               "and https://www.tradingview.com/chart/XAUUSD/Gg77Hh66-GOLD-SHORT/")
        + "</ul>")


def test_parse_page_and_zip(tmp_path):
    rows = parse_page(PAGE, "2021-07.html")
    assert [r["id"] for r in rows] == [1, 2, 3, 4]
    assert rows[0]["time"] == datetime(2021, 7, 5, 9, 35, tzinfo=UTC)
    assert rows[1]["text"] == "Entry: Rejection of structure\nStoploss: Above structure"
    assert rows[1]["media"] == ["12.jpg"]
    z = tmp_path / "site.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("site/2021-07.html", PAGE)
        f.writestr("site/index.html", "<html></html>")
        f.writestr("site/static/main.js", "")
    msgs = read_site(z)
    assert msgs.height == 4 and msgs["time"].dtype == pl.Datetime("us", "UTC")
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "2021-07.html").write_text(PAGE)
    assert export_hash(read_site(folder)) == export_hash(msgs)


def test_reading_titles():
    assert side_of("VIP-EURJPY-SHORT") == -1 and side_of("NZDJPY-Big-Potential-LONG") == 1
    assert side_of("AUDUSD-How-To-Trade-This-Channel") == 0 and side_of("LONG-or-SHORT") == 0
    assert bias_of("VIP-GBP-INDEX-BEARISH") == -1 and bias_of("JPY-Index-Bullish") == 1
    assert bias_of("VIP-JPY-Index-Neutral") == 0 and bias_of("How-To-Use-Index") is None
    assert index_currency("NZDWCU") == "NZD" and index_currency("JPYBASKET") == "JPY"
    assert index_currency("6S1!") == "CHF" and index_currency("6J1!") == "JPY" and index_currency("DXY") == "USD"
    assert index_currency("EURUSD", "EUR-Index-Bullish") is None       # a pair is never an index
    assert index_currency("FOO", "VIP-CAD-INDEX-Bearish") == "CAD"


def test_calls_dedup_by_code():
    msgs = pl.DataFrame(parse_page(PAGE, "p"))
    s = pair_setups(msgs)
    assert s.select("symbol", "side", "posts").rows() == [("EURJPY", -1, 2)]      # gold and the no-side idea dropped
    assert s["time"][0] == datetime(2021, 7, 5, 9, 35, tzinfo=UTC)                # the first post
    c = index_calls(msgs)
    assert sorted(c.select("currency", "bias").rows()) == [("CHF", -1), ("JPY", 1)]


#!-- test 1
def test_signed_moves_use_only_closes_after_the_call():
    n = 400
    t_close = np.array([int((T0 + timedelta(hours=k + 1)).timestamp() * 1e6) for k in range(n)])
    rng = np.random.default_rng(0)
    logv = np.cumsum(rng.normal(0, 1e-3, n))
    logv[300:] += 0.05                                     # a jump at the close of bar 300
    ev = pl.DataFrame({"time": [T0 + timedelta(hours=300, minutes=30), T0 + timedelta(hours=290)],
                       "sign": [1, 1], "key": ["X", "X"]})
    m = signed_moves(t_close, logv, ev, (24,), vol_bars=48)
    after, before = m.sort("time")["ret_bp"].to_list()[::-1]
    assert before > 300                                    # the call before the jump earns it
    assert abs(after) < 300                                # the call after it doesn't
    short = signed_moves(t_close, logv, ev.with_columns(pl.lit(-1).alias("sign")), (24,), vol_bars=48)
    assert np.allclose(short["z"].to_numpy(), -m["z"].to_numpy())


def test_permutation_p_is_deterministic_and_sane():
    rng = np.random.default_rng(1)
    raw = rng.normal(0, 1, 200)
    sign = np.where(raw > 0, 1, -1)                        # perfect calls
    m = pl.DataFrame({"raw_z": raw, "sign": sign, "z": raw * sign, "key": rng.choice(["A", "B"], 200)})
    p = permutation_p(m, 200)
    assert p == permutation_p(m, 200) and p < 0.01
    m2 = m.with_columns(pl.Series("sign", rng.choice([1, -1], 200))).with_columns((pl.col("raw_z") * pl.col("sign")).alias("z"))
    assert permutation_p(m2, 200) > 0.01


#!-- test 2
def _hours(path: list[float]) -> pl.DataFrame:
    t = [T0 + timedelta(hours=k) for k in range(len(path))]
    c = np.asarray(path)
    return pl.DataFrame({"time": t, "mid_open": c, "mid_high": c + 0.05, "mid_low": c - 0.05, "mid_close": c,
                         "bid_close": c - 0.01, "ask_close": c + 0.01}).with_columns(pl.col("time").cast(pl.Datetime("us", "UTC")))


def test_break_trigger_and_swing_stop():
    path = [100.0] * 40 + [99.5, 99.0, 98.5, 98.0, 100.5] + [100.5] * 20
    h = _hours(path)
    cfg = WickConfig(swing_bars=24, break_bars=5, window_hours=72)
    ev = pl.DataFrame({"time": [T0 + timedelta(hours=40)], "side": [1], "code": ["a"]})
    p, missed = trigger_proposals(h, ev, cfg, "EURJPY", "wick")
    assert missed == 0 and p.height == 1
    assert p["time"][0] == T0 + timedelta(hours=45)       # bar 44 (100.5) closes above the 5-bar high, at 45:00
    assert p["stop_loss"][0] == pytest.approx(98.0 - 0.05)  # lowest low of the last 24 bars
    # a short on the same path never breaks down within the window after the rally
    ev2 = pl.DataFrame({"time": [T0 + timedelta(hours=45)], "side": [-1], "code": ["b"]})
    p2, missed2 = trigger_proposals(h, ev2, cfg, "EURJPY", "wick")
    assert p2.height == 0 and missed2 == 1
    # the post trigger enters at the post, stop from the bars closed by then
    p3, _ = trigger_proposals(h, ev, cfg.model_copy(update={"trigger": "post"}), "EURJPY", "wick")
    assert p3["time"][0] == T0 + timedelta(hours=40) and p3["stop_loss"][0] == pytest.approx(99.95)


def test_random_sides_fixed_per_code():
    a = random_sides(["x", "y", "z"], 3)
    assert a.tolist() == random_sides(["x", "y", "z"], 3).tolist()
    assert random_sides(["z"], 3)[0] == a[2]                # independent of the other codes
    big = random_sides([str(k) for k in range(2000)], 0)
    assert abs(big.mean()) < 0.1


def _market(symbol: str, seed: int, days: int = 40) -> MarketData:
    n = days * 1440
    t = pl.datetime_range(T0 - timedelta(days=10), T0 - timedelta(days=10) + timedelta(minutes=n - 1), "1m",
                          time_unit="us", time_zone="UTC", eager=True)
    t = t.filter(t.dt.weekday() <= 5)
    c = 130 + np.cumsum(np.random.default_rng(seed).normal(0, 0.01, len(t)))
    return MarketData.from_frames(symbol, minute_bars(t, c, spread=0.01))


def test_study_end_to_end(tmp_path):
    mds = {"EURJPY": _market("EURJPY", 1), "GBPJPY": _market("GBPJPY", 2)}
    closes = (pl.concat([hourly_from_minutes(md.minutes).select("time", pl.col("mid_close").alias("close"),
                                                                pl.lit(s).alias("symbol")) for s, md in mds.items()])
              .pivot(on="symbol", index="time", values="close").sort("time"))
    setups = pl.DataFrame({"symbol": ["EURJPY", "EURJPY", "GBPJPY", "USDCHF"], "side": [1, -1, 1, 1],
                           "time": [T0 + timedelta(days=d, hours=10) for d in (1, 3, 2, 2)],
                           "code": ["a1", "a2", "b1", "c1"], "title": ["t"] * 4, "posts": [1] * 4})
    calls = pl.DataFrame({"currency": ["JPY"], "bias": [1], "symbol": ["JPYWCU"], "time": [T0 + timedelta(days=1)],
                          "code": ["i1"], "title": ["t"], "posts": [1]})
    cfg = WickConfig(data="synthetic", random_seeds=3, permutations=20, vol_days=2, horizons_hours=(24,))
    res = study_from_data(cfg, setups, calls, closes, mds)
    assert res.info["skipped_pairs"] == ["USDCHF"] and res.info["setups_tested"] == 3
    assert set(res.episodes["kind"].unique()) == {"real", "random"}
    assert res.episodes["policy"].n_unique() == 2
    d = res.direction()
    assert d.filter(pl.col("test") == "pair_setups")["n"][0] == 3
    v = res.vs_random()
    assert v["seeds"].to_list() == [3, 3]
    assert len(res.conclusions()) >= 4
    path = res.save(tmp_path)
    assert "title" not in pl.read_parquet(path / "setups.parquet").columns
    back = WickResults.load(path)
    assert back.cfg == cfg and back.episodes.height == res.episodes.height
    assert "## Test 2" in (path / "brief.md").read_text()


def test_years_and_layout(tmp_path):
    s = pl.DataFrame({"time": [datetime(2021, 7, 5, tzinfo=UTC), datetime(2022, 2, 13, tzinfo=UTC)]})
    assert study_years(s, s.head(0), WickConfig()) == [2021, 2022]
    late = pl.DataFrame({"time": [datetime(2023, 12, 20, tzinfo=UTC)]})
    with pytest.raises(ValueError, match="lockbox"):
        study_years(late, late.head(0), WickConfig())
    assert PROJECT.key == "manual/p05_wicktator" and "export" in PROJECT.data_dirs
    assert results_dir(tmp_path).name == "results"
    assert WickConfig().hash != WickConfig(trigger="post").hash
