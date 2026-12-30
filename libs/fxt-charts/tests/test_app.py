"""The real app in one offscreen window: what the charts hold must match what Python says."""

import json

import pytest

from fxtshell import AppInfo


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    from driver import Driver

    home = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(AppInfo, "config_dir", property(lambda self: home / "config"))
        m.setattr(AppInfo, "data_dir", property(lambda self: home / "data"))
        d = Driver()
        d.home = home
        d.until(lambda: d.js("!!window.fxtWorkspace"), what="page start")
        drawn(d)
        yield d
        d.close()


HELD = """[...fxtIndicators].map(i => ({
    id: i.spec.id, symbol: i.ctx.symbol.split(":").pop(), tf: i.ctx.timeframe, inputs: i.inputs, idle: !i.busy,
    bars: i.ctx.bars().map(b => [b.time, b.open, b.high, b.low, b.close, b.volume]),
    rows: i.held ? i.ctx.bars().map(b => i.held.rows.get(b.time) || null) : null }))"""


def drawn(d, count=6):
    d.settle()
    d.until(lambda: d.js("[...fxtIndicators].filter(i => i.held && !i.busy).length") == count, what="indicators")


def assert_matches_python(d):
    svc = d.charts.service
    held = d.js(HELD)
    assert len(held) == 6
    for h in held:
        times = [b[0] for b in h["bars"]]
        assert h["bars"] == svc.bars(h["symbol"], h["tf"], start=times[0]), (h["symbol"], h["tf"])
        truth = svc.indicator(h["id"], h["symbol"], h["tf"], h["inputs"], times[0], times[-1])
        assert truth["time"] == times
        assert [list(r) for r in zip(*truth["values"].values())] == \
               [dict_order(h["id"], r, truth["values"]) for r in h["rows"]], h["id"]


def dict_order(id, row, values):
    """The page keeps values in plot order; Python's dict may use another."""
    from fxtcharts.indicators import get
    by_key = dict(zip([p.key for p in get(id).plots], row))
    return [by_key[k] for k in values]


def test_first_run_layout(app):
    assert app.js("fxtWorkspace.cells().map(c => c.symbol + ' ' + c.timeframe)") == [
        "EURUSD 60", "EURUSD 15", "GBPUSD 240", "USDJPY 1D"]
    s = [i for i in app.js("fxtWorkspace.cell('c1').chart.inspect()")["indicators"] if i["nativeType"] != "fxt.marks"]
    assert [i["nativeType"] for i in s] == ["fxt.bbands", "fxt.bbands", "fxt.rsi"]
    assert s[0]["paneId"] == s[1]["paneId"] == "price" != s[2]["paneId"]           # RSI has its own pane
    assert_matches_python(app)


def test_scrolling_to_a_stretch_of_time(app):
    answers = []
    app.charts.rangeShown.connect(answers.append)
    symbol = app.js("fxtWorkspace.cells()[0].symbol").split(":")[-1]
    tf = app.js("fxtWorkspace.cells()[0].timeframe")
    seen = "(r => [r.from, r.to])(fxtWorkspace.cells()[0].chart.getVisibleRange())"
    before = app.js(seen)
    bars = app.charts.service.feed.bars(symbol, {"D": "1D"}.get(tf, tf))
    start = int(bars.time[-min(len(bars) - 50, 5000)])                            # beyond the first page
    app.charts.show_range(symbol, start, start + 3600)
    app.until(lambda: answers, what="scrolled")
    now = app.js(seen)
    assert answers == [""] and now[0] <= start * 1000 <= now[1] < before[1]
    app.charts.show_latest()
    app.wait(200)
    assert app.js(seen)[1] == before[1]
    app.charts.show_range("nothing", start, start)
    app.until(lambda: len(answers) == 2, what="refused")
    assert answers[1] == "symbol"


def test_stepping(app):
    for step in ("1", "15", "240", "1D"):
        app.player.step = step
        for _ in range(4):
            app.player.stepForward()
            app.settle()
        drawn(app)
        assert_matches_python(app)


def test_steps_faster_than_the_page_can_draw(app):
    app.player.step = "5"
    for _ in range(25):
        app.player.stepForward()
    drawn(app)
    assert_matches_python(app)


def test_playing(app):
    app.player.step, app.player.speed = "15", 20
    before = app.feed.cursor
    app.player.play()
    app.wait(3000)
    app.player.pause()
    drawn(app)
    assert app.feed.cursor > before + 10 * 900
    assert_matches_python(app)


def test_switching_a_chart_while_playing(app):
    app.player.play()
    app.wait(400)
    app.js("fxtWorkspace.cell('c1').chart.setMarket({symbol: 'AUDUSD', timeframe: '5'}), 0")
    app.wait(1500)
    app.player.pause()
    drawn(app)
    assert {(h["symbol"], h["tf"]) for h in app.js(HELD) if h["id"] == "rsi"} == {("AUDUSD", "5")}
    assert_matches_python(app)
    assert ("AUDUSD", "5") in app.charts.service.watched


def test_going_back_keeps_the_workspace(app):
    app.player.stepBack()
    drawn(app)
    assert_matches_python(app)
    assert app.player.goTo("2024-11-05 09:30") == ""
    drawn(app)
    assert_matches_python(app)
    newest = max(h["bars"][-1][0] for h in app.js(HELD))
    assert newest < app.feed.cursor * 1000 == 1730799000000
    bands = [h["inputs"] for h in app.js(HELD) if h["id"] == "bbands"]
    assert sorted((b["length"], b["mult"]) for b in bands) == [(20, 2), (50, 2.5)]
    assert "data runs" in app.player.goTo("2010-01-01") and "date like" in app.player.goTo("soon")


def test_changing_an_input(app):
    app.js("fxtWorkspace.cell('c1').chart.indicators().find(i => i.nativeType === 'fxt.rsi').setInput('length', 7), 0")
    drawn(app)
    assert [h["inputs"]["length"] for h in app.js(HELD) if h["id"] == "rsi"] == [7]
    assert_matches_python(app)


def test_theme_follows_the_shell(app):
    app.shell.prefs.set("appearance", "theme_id", "light")
    app.wait(400)
    assert app.js("fxtWorkspace.cell('c1').chart.renderer.getConfig()") is not None
    assert app.js("getComputedStyle(document.body).backgroundColor") == "rgb(244, 245, 247)"
    chosen = "getComputedStyle(document.querySelector('.vela-cell')).getPropertyValue('--vela-selected-bg').trim().toLowerCase()"
    assert app.js(chosen) == app.shell.theme.c["accent"].lower()
    box = """(() => { const e = document.createElement('i'); e.dataset.slot = 'checkbox'; e.dataset.state = 'checked';
        document.querySelector('.vela-cell').append(e); const c = getComputedStyle(e).backgroundColor; e.remove(); return c })()"""
    accent = app.shell.theme.c["accent"].lstrip("#")
    assert app.js(box) == "rgb({}, {}, {})".format(*bytes.fromhex(accent))
    app.shell.prefs.set("appearance", "theme_id", "dark")


def test_workspace_is_saved_and_nothing_failed(app):
    app.wait(900)
    saved = json.loads(json.loads((app.home / "data" / "demo.json").read_text())["layout"])
    main = next(c for c in saved["charts"] if c["id"] == "c1")
    assert "AUDUSD" in main["symbol"] and [n for n in ("bbands", "rsi") if n in str(main["indicators"]["natives"])] == ["bbands", "rsi"]
    assert app.errors == []


def test_long_settings_pages_show_a_scroll_bar(app):
    app.js("fxtWorkspace.chart.renderer.openSettings(), 0")
    app.wait(600)
    bar = app.js("""(() => {
        const look = root => { for (const e of root.querySelectorAll("*")) {
            if (e.className === "vela-sd-pane") return e;
            const hit = e.shadowRoot && look(e.shadowRoot); if (hit) return hit } };
        const e = look(document); return [e.scrollHeight > e.clientHeight, e.offsetWidth - e.clientWidth] })()""")
    app.js("fxtWorkspace.chart.renderer.closeDialogs(), 0")
    assert bar[0] and bar[1] > 0


def test_a_monthly_chart(app):
    app.js("fxtWorkspace.cell('c1').chart.setMarket({symbol: 'AUDUSD', timeframe: '1M'}), 0")
    drawn(app)
    app.until(lambda: app.charts.activeTimeframe == "1M", what="the app hears about it")
    app.player.goTo("2025-01-30 12:00")
    drawn(app)
    for _ in range(4):                                              # into February
        app.feed.step("1D")
        drawn(app)
    assert_matches_python(app)
    newest = next(h["bars"][-1][0] for h in app.js(HELD) if h["tf"] in ("1M", "M"))
    assert newest == 1738368000000                                  # 1 February 2025


def test_offered_symbols(app, monkeypatch):
    """Symbols the feed doesn't have can be chosen, and the app gets them or says why not."""
    from fxtcharts import Instrument

    made = app.feed.source
    extra = Instrument("SPX", "An index", 2, "index", source="web-data", source_name="Yahoo: my stocks", resolution=86_400)
    other = Instrument("EURUSD", "Another euro", 5, source="web-data", source_name="Yahoo: my stocks")
    asked, before = [], app.js("[fxtWorkspace.cell('c1').symbol, fxtWorkspace.cell('c1').timeframe]")
    app.js("(fxtWorkspace.cell('c1').setTimeframe('60'), 0)")
    app.settle()
    app.charts.wanted.connect(asked.append)
    app.charts.offer([extra, other])
    app.until(lambda: app.js("fxtWorkspace.feed.symbols().length") > 4, what="the offer")

    app.js("(fxtWorkspace.symbolPicker.open(), 0)")
    app.wait(400)
    badges = app.js("[...document.querySelectorAll('.vela-sp-row')].map(r => [r.dataset.ticker, getComputedStyle(r.querySelector('.vela-sp-badge') || r, '::after').content])")
    assert len(badges) == len(app.feed.instruments) + 2 and [b for b in badges if "Yahoo" in b[1]] == [["SPX", '"Yahoo: my stocks"'], ["EURUSD", '"Yahoo: my stocks"']]
    app.js("([...document.querySelectorAll('.vela-sp-row')].find(r => r.dataset.ticker === 'SPX').click(), 0)")
    app.until(lambda: asked == ["web-data:SPX"], what="the page asks")
    app.until(lambda: app.charts.activeSymbol == "web-data:SPX", what="the active chart")
    moved = app.feed.step("60")                                   # the others go on meanwhile
    app.settle()
    assert app.feed.cursor == moved and app.js("fxtWorkspace.cell('c1').chart.bars?.length ?? 0") == 0

    bars, instruments = made.bars, made.instruments
    monkeypatch.setattr(made, "instruments", lambda: [*instruments(), extra])
    monkeypatch.setattr(made, "bars", lambda id: bars("USDJPY" if id == extra.id else id))
    app.feed.refresh()
    app.charts.supply(extra.id)
    app.until(lambda: extra.id in {s for s, _ in app.charts.service.watched}, what="bars")
    assert app.js("fxtWorkspace.cell('c1').timeframe") == "D"      # it has no hours
    assert app.js("fxtWorkspace.feed.displayPrefix('web_data:SPX')") == "Yahoo: my stocks"

    app.js("(fxtWorkspace.cell('c1').setSymbol('web_data:EURUSD'), 0)")
    app.until(lambda: len(asked) == 2)
    app.charts.supply("web-data:EURUSD", "They want money for it.")
    app.wait(200)
    assert "web-data:EURUSD" not in {s for s, _ in app.charts.service.watched}
    app.js(f"(fxtWorkspace.cell('c1').setSymbol('fxt:{before[0]}'), fxtWorkspace.cell('c1').setTimeframe('{before[1]}'), 0)")
    drawn(app)
    assert_matches_python(app)
