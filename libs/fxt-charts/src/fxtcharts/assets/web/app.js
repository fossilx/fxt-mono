// The chart workspace: tiling, menus, drawings and saved layouts come from Vela; bars, indicators,
// lines and the clock come from Python.
(async () => {
    "use strict";
    const { VelaWorkspace, layoutForGrid, sharedBarStore } = window.VelaKit;
    const el = document.getElementById("workspace");
    const host = await window.connectHost();
    const hello = await host.request("hello");

    // Python names an instrument "lake:EURUSD", or "EURUSD" without a source. The library wants a data
    // provider for each source, whose name can't have dashes. A name the library uses may lack the source.
    const providerOf = s => (s.source || "fxt").replaceAll("-", "_");
    const known = new Map(), byId = new Map();
    const labels = {};                                           // provider -> what the user calls the source
    const here = new Set(hello.symbols.map(s => s.id));          // what Python has bars of; the rest is on offer
    function learn(symbols) {
        for (const s of symbols) {
            byId.set(s.id, s);
            labels[providerOf(s)] = s.name || "";
            known.set((providerOf(s) + ":" + s.ticker).toLowerCase(), s.id);
        }
    }
    learn(hello.symbols);
    learn(hello.offered);
    for (const s of hello.symbols)
        for (const old of [s.ticker, "fxt:" + s.ticker])         // also in layouts saved without sources
            if (!known.has(old.toLowerCase())) known.set(old.toLowerCase(), s.id);
    host.idOf = symbol => known.get(symbol.toLowerCase()) ?? symbol;
    host.digits = id => byId.get(id)?.digits ?? 5;
    const nameOf = id => { const s = byId.get(id); return s && s.source ? providerOf(s) + ":" + s.ticker : s ? s.ticker : id; };

    window.registerPythonIndicators(host, hello.indicators);

    // Qt repeats a resting mouse's position after every frame. The charts redraw on each move, which
    // makes the next frame, so they would never stop redrawing. Drop moves that go nowhere. First of all
    // the mouse handlers, so nothing else sees them.
    for (const type of ["pointermove", "mousemove"]) {
        let last = "", target = null;
        window.addEventListener(type, e => {
            const now = [e.clientX, e.clientY, e.buttons, e.ctrlKey, e.shiftKey, e.altKey, e.metaKey].join();
            const on = e.composedPath()[0];
            if (now === last && on === target) e.stopImmediatePropagation();
            last = now;
            target = on;
        }, true);
    }

    const marks = window.createMarks(host);                      // before the charts: its mouse handlers come first
    hello.marks.forEach(marks.set);

    const TF = { D: "1D", W: "1W", M: "1M" };                             // the library's short spellings
    const keyOf = (symbol, tf) => symbol + "|" + (TF[tf] || tf);
    const toBar = r => ({ time: r[0], open: r[1], high: r[2], low: r[3], close: r[4], volume: r[5] });

    // ---- data: the library asks for history, then listens for changes
    const listeners = new Map();                                 // "lake:EURUSD|60" -> Set of callbacks
    const newest = new Map();                                    // "lake:EURUSD|60" -> time of the last bar handed out
    function watchChanged() {
        return host.request("watch", { series: [...listeners.keys()].map(k => k.split("|")).filter(([s]) => here.has(s)) });
    }
    const waiting = new Map();                                   // symbol -> { promise, resolve, reject }
    function want(symbol) {                                      // the app may have to download it first
        if (here.has(symbol)) return Promise.resolve();
        if (!waiting.has(symbol)) {
            const w = {};
            w.promise = new Promise((resolve, reject) => Object.assign(w, { resolve, reject }));
            waiting.set(symbol, w);
            host.call("want", symbol);
        }
        return waiting.get(symbol).promise;
    }
    host.on("supply", ({ symbol, problem }) => {
        const w = waiting.get(symbol);
        waiting.delete(symbol);
        if (!problem) here.add(symbol);
        if (w) problem ? w.reject(new Error(problem)) : w.resolve();
    });
    const provider = name => ({
        info: () => ({ name, displayName: labels[name], supportedTimeframes: hello.timeframes, capabilities: {} }),
        listSymbols: async () => symbolRows().filter(r => r.provider === name).map(({ provider, ...row }) => row),
        async getSymbolInfo(ticker) {
            const s = byId.get(host.idOf(name + ":" + ticker));
            return s && { ticker, description: s.description, type: s.type, timezone: s.timezone,
                          session: s.hours, mintick: s.tick, pipsize: s.pip,
                          timeframes: { finest: s.timeframes[0], default: s.usual, list: s.timeframes } };
        },
        async getBars(ticker, tf, range = {}) {
            const symbol = host.idOf(name + ":" + ticker), s = byId.get(symbol);
            if (s && !s.timeframes.includes(TF[tf] || tf))       // the library then shows one that it does have
                throw Object.assign(new Error(`${ticker} has no ${tf} bars`), {
                    name: "DataUnavailableError", reason: "timeframe", symbol: ticker, timeframe: tf,
                    finest: s.timeframes[0], default: s.usual });
            await want(symbol).catch(problem => {
                throw Object.assign(problem, { name: "DataUnavailableError", reason: "range", symbol: ticker, timeframe: tf });
            });
            const rows = await host.request("bars", { symbol, tf, start: range.from ?? null,
                                                      end: range.to ?? null, limit: range.limit ?? null });
            const key = keyOf(symbol, tf);
            if (rows.length) newest.set(key, Math.max(newest.get(key) || 0, rows[rows.length - 1][0]));
            return rows.map(toBar);
        },
        subscribe(ticker, tf, onBar) {
            const symbol = host.idOf(name + ":" + ticker), key = keyOf(symbol, tf);
            if (!byId.get(symbol)?.timeframes.includes(TF[tf] || tf)) return () => {};
            if (!listeners.has(key)) listeners.set(key, new Set());
            listeners.get(key).add(onBar);
            // The clock may have moved between loading the history and this call: catch up.
            want(symbol).then(watchChanged).then(() => host.request("bars", { symbol, tf, start: newest.get(key) ?? null, limit: 5000 }))
                .then(rows => { if (listeners.get(key)?.has(onBar)) rows.forEach(r => onBar(toBar(r))); }, () => {});
            return () => {
                const set = listeners.get(key);
                if (!set || !set.delete(onBar)) return;
                if (!set.size) { listeners.delete(key); watchChanged(); }
            };
        },
    });
    let rows = null;
    const symbolRows = () => rows ??= [...byId.values()].map(s =>
        ({ ticker: s.ticker, description: s.description, type: s.type, provider: providerOf(s) }));

    // The library shows a provider's name in capitals. Show what the user calls the source instead.
    const badges = document.head.appendChild(document.createElement("style"));
    function showLabels() {
        badges.textContent = Object.entries(labels).filter(([, label]) => label).map(([name, label]) => {
            const badge = `:is(.vela-sp-badge, .vela-cp-badge)[data-p="${name}"]`;
            return `${badge} { font-size: 0; letter-spacing: 0; text-transform: none; }
                    ${badge}::after { content: ${JSON.stringify(label)}; font-size: 11px; font-weight: 500; }`;
        }).join("\n");
    }
    showLabels();

    // ---- look: follow the shell's theme
    const chartTheme = t => ({
        background: t.chart.background, textColor: t.chart.text, gridColor: t.chart.grid, borderColor: t.colors.border,
        upColor: t.chart.upCandle, downColor: t.chart.downCandle, fontFamily: `"${t.font}", sans-serif`,
        ui: { accent: t.colors.accent, tokens: {
            bg: t.colors.surface,                                                 // the toolbars look like the app
            "selected-bg": t.colors.accent, "selected-fg": t.colors.accentText,   // checked boxes, main buttons: white otherwise
        } },
    });
    // The library saves every color with a layout. Remember which theme they came from (`from`), so a layout
    // opened in another theme gets its colors, except for those the user picked.
    const THEMED = {
        "layout.background": "background", "layout.textColor": "textColor", "layout.fontFamily": "fontFamily",
        "grid.vertLines.color": "gridColor", "grid.horzLines.color": "gridColor",
        "priceScale.borderColor": "borderColor", "panes.separatorColor": "borderColor",
        ...Object.fromEntries(["candles.upColor", "candles.borderUpColor", "candles.wickUpColor", "bars.upColor"].map(k => [k, "upColor"])),
        ...Object.fromEntries(["candles.downColor", "candles.borderDownColor", "candles.wickDownColor", "bars.downColor"].map(k => [k, "downColor"])),
    };
    const soft = c => /^#[0-9a-f]{6}$/i.test(c) ? `rgba(${[1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)).join(",")},0.5)` : c;
    function rethemed(state, from) {
        const now = chartTheme(host.theme);
        const put = (config, path, was, value) => {
            const keys = path.split("."), last = keys.pop(), at = keys.reduce((o, k) => o?.[k], config);
            if (at && last in at && (!from || at[last] === was)) at[last] = value;
        };
        for (const { rendererConfig } of state.charts) {
            for (const [path, key] of Object.entries(THEMED)) put(rendererConfig, path, from?.[key], now[key]);
            for (const key of ["upColor", "downColor"]) put(rendererConfig, "columns." + key, soft(from?.[key] ?? ""), soft(now[key]));
        }
    }
    function applyPageTheme(t) {
        document.body.style.background = t.colors.bg;
        document.body.style.setProperty("--chart-bg", t.chart.background);
        document.documentElement.style.scrollbarColor = `${t.colors.textFaint} transparent`;    // the library's dialogs inherit it
    }

    // ---- the workspace
    // Layouts always name the source, so a chart can't turn into another one that has the same symbol.
    // `missing` is for charts of an instrument that the feed doesn't have (any more). One that is only on offer
    // counts as missing: a layout must not start a download.
    const absent = [];                                           // indicators that are gone, with the settings the library drops
    function opened(layout, missing) {
        try {
            const state = JSON.parse(layout);
            rethemed(state, state.theme);
            for (const c of state.charts) for (const n of c.indicators?.natives ?? [])
                if (n.type?.startsWith("fxt.") && !hello.indicators.some(i => "fxt." + i.id === n.type)) absent.push([c.id, n]);
            delete state.theme;
            return named(state, missing);
        } catch (e) { return layout; }
    }
    function toSave(layout) {
        try {
            const state = JSON.parse(layout), left = [...absent];
            for (const c of state.charts) if (c.indicators?.natives) c.indicators.natives = c.indicators.natives.map(n => {
                const at = left.findIndex(([id, old]) => id === c.id && old.type === n);
                return at < 0 ? n : left.splice(at, 1)[0][1];
            });
            return named({ ...state, theme: chartTheme(host.theme) });
        } catch (e) { return layout; }
    }
    function named(state, missing) {
        for (const c of state.charts) {
            const id = host.idOf(c.symbol);
            c.symbol = here.has(id) || !missing ? nameOf(id) : missing;
            c.bars = MOST;                                       // older layouts had less
        }
        return JSON.stringify(state);
    }
    // Charts begin with one page of bars and get more when scrolled back, up to the limit.
    const PAGE = 3000, MOST = 20000;
    let ws = null;
    let saved = opened(hello.layout, nameOf(hello.start.charts[0].symbol));
    const storage = {
        get: () => saved,
        set: (_key, value) => { saved = value; host.call("saveLayout", toSave(value)); },
    };

    function reportActive() {
        const cell = ws && ws.active;
        if (cell) host.call("activeChart", host.idOf(cell.symbol), TF[cell.timeframe] || cell.timeframe);
    }
    function follow(cell) {
        marks.attach(cell.chart);
        for (const event of ["load:start", "market:changed"])     // a download may lie between the two
            cell.chart.on(event, () => setTimeout(reportActive, 0));
    }

    function open() {
        const first = !saved, { rows, cols, charts } = hello.start;
        const names = charts.map((_, i) => "c" + (i + 1));
        const start = charts.map(c => ({ symbol: nameOf(c.symbol), timeframe: c.timeframe }));
        newest.clear();
        ws = new VelaWorkspace(el, {
            layout: layoutForGrid(rows, cols).id,
            ...start[0],
            bars: MOST,
            history: { mode: "paged", pageBars: PAGE },
            cells: Object.fromEntries(start.map((c, i) => [names[i], c])),
            providers: Object.fromEntries(Object.keys(labels).map(name => [name, () => provider(name)])),
            timeframes: hello.timeframes,
            theme: chartTheme(host.theme),
            sync: { crosshair: true },
            live: true,
            volume: false,
            bottombar: false,                                    // its clock shows the real time, not the feed's
            autofocus: true,
            countdown: false,
            settings: { hidden: ["canvas.theme", "scales.price-scale.countdown"] },
            persist: "fxt-charts",
            storage,
        });
        for (const picker of [ws.symbolPicker, ws.comparePicker]) picker?.setSource(symbolRows);
        ws.feed.displayPrefix = symbol => labels[providerOf(byId.get(host.idOf(symbol)) ?? {})] || null;
        if (first) charts.forEach((c, i) => c.indicators.forEach(ind =>
            ws.cell(names[i]).chart.addNativeIndicator("fxt." + ind.id, { inputs: ind.params })));
        ws.cells().forEach(follow);
        ws.on("cell:created", ({ id }) => follow(ws.cell(id)));
        ws.on("cell:active", reportActive);
        ws.keymap.register({ id: "fxt.enlarge", keys: "mod+enter", label: "Enlarge chart, or back to the grid", category: "Chart",
                             run: e => { if (!e.repeat) ws.maximizeCell(ws.maximizedCell ? null : ws.active.id); return true; } });
        for (const k of host.shortcuts)
            ws.keymap.register({ ...k, run: () => { host.call("shortcut", k.id); return true; } });
        window.fxtWorkspace = ws;                                // for the console and the tests
        window.fxtMarks = marks;
        reportActive();
    }

    // Going back in time: drop every loaded bar and build the same workspace again.
    function reopen() {
        const enlarged = ws.maximizedCell;                       // not part of the saved state
        saved = JSON.stringify(ws.getState());
        ws.destroy();
        showing++;
        widths.clear();
        listeners.clear();
        sharedBarStore.clear();
        el.replaceChildren();
        open();
        if (enlarged) ws.maximizeCell(enlarged);
    }

    const afterPaint = done => requestAnimationFrame(() => setTimeout(done, 0));
    host.on("bars", update => {
        for (const [key, rows] of Object.entries(update.bars)) {
            newest.set(key, rows[rows.length - 1][0]);
            for (const onBar of [...(listeners.get(key) || [])]) rows.forEach(r => onBar(toBar(r)));
        }
        afterPaint(() => host.call("drawn"));
    });
    host.on("reload", () => { reopen(); afterPaint(() => host.call("drawn")); });
    host.on("marks", marks.set);
    host.on("offer", ({ symbols, timeframes }) => {
        hello.timeframes = timeframes;                           // the menu has new ones the next time it is built
        const before = new Set(Object.keys(labels));
        learn(symbols);
        rows = null;
        showLabels();
        for (const name of Object.keys(labels)) if (!before.has(name)) ws.feed.registerProvider(name, provider(name));
    });

    // ---- scrolling to a stretch of time, and back
    const barTime = tf => 60000 * (Number(tf) || { D: 1440, W: 10080, M: 43200 }[tf.slice(-1)]);
    const widths = new Map();                                    // chart -> how much time it showed before
    let showing = 0;
    const soon = chart => new Promise(done => {                  // more history has come, or nothing happens
        const finish = () => { clearTimeout(timer); if (typeof off === "function") off(); done(); };
        const timer = setTimeout(finish, 1500);
        const off = chart.on("history:progress", finish);
    });
    async function showRange(cell, { symbol, from, to }, run) {
        const chart = cell.chart, bar = barTime(cell.timeframe);
        const room = Math.max(0.25 * (to - from), 30 * bar), first = from - room;
        const count = await host.request("count", { symbol, tf: TF[cell.timeframe] || cell.timeframe, start: first });
        if (count > MOST || run !== showing) return false;
        const before = chart.getVisibleRange();
        if (!before) return false;
        if (!widths.has(chart)) widths.set(chart, before.to - before.from);
        for (let n = 0; n < MOST / PAGE + 2 && run === showing; n++) {
            const more = soon(chart);
            chart.setVisibleRange({ from: first, to: to + room });
            if (chart.getVisibleRange()?.from <= from) break;    // it is loaded; else this made it load a page
            await more;
        }
        return true;
    }
    host.on("range", async range => {
        const run = ++showing, cells = ws.cells().filter(c => host.idOf(c.symbol) === range.symbol);
        const shown = await Promise.all(cells.map(c => showRange(c, range, run).catch(() => false)));
        if (run === showing) host.call("rangeAnswer", shown.some(Boolean) ? "" : cells.length ? "far" : "symbol");
    });
    host.on("restart", () => {
        host.call("saveLayout", toSave(JSON.stringify(ws.getState())));
        host.call("readyToRestart");
    });
    host.on("latest", () => {
        showing++;
        for (const cell of ws.cells()) {
            const width = widths.get(cell.chart), last = newest.get(keyOf(host.idOf(cell.symbol), cell.timeframe));
            if (width && last) cell.chart.setVisibleRange({ from: last - width, to: last + 10 * barTime(cell.timeframe) });
        }
        widths.clear();
    });
    host.on("shortcuts", () => ws.keymap.handleKeydown(new KeyboardEvent("keydown", { key: "?", shiftKey: true })));
    host.on("theme", theme => {
        host.theme = theme;
        applyPageTheme(theme);
        ws.setTheme(chartTheme(theme));
    });

    // Qt doesn't show a page's mouse cursor inside QML, so report it.
    let shown = "";
    const report = e => {
        const css = marks.cursor(e) || (e.target instanceof Element ? getComputedStyle(e.composedPath()[0] instanceof Element
            ? e.composedPath()[0] : e.target).cursor : "");
        if (css !== shown) { shown = css; host.call("pageCursor", css); }
    };
    for (const type of ["pointermove", "pointerdown", "pointerup"]) document.addEventListener(type, report, { capture: true, passive: true });

    applyPageTheme(host.theme);
    open();
    afterPaint(() => host.call("drawn"));                        // moves made before the page was here need no drawing
})();
