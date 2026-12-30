// The chart workspace: tiling, menus, drawings and saved layouts come from Vela; bars, indicators,
// lines and the clock come from Python.
(async () => {
    "use strict";
    const { VelaWorkspace, layoutForGrid, sharedBarStore } = window.VelaKit;
    const el = document.getElementById("workspace");
    const host = await window.connectHost();
    const hello = await host.request("hello");
    host.digits = symbol => hello.symbols.find(s => s.ticker === symbol)?.digits ?? 5;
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
    const listeners = new Map();                                 // "EURUSD|60" -> Set of callbacks
    const newest = new Map();                                    // "EURUSD|60" -> time of the last bar handed out
    function watchChanged() {
        return host.request("watch", { series: [...listeners.keys()].map(k => k.split("|")) });
    }
    const provider = {
        info: () => ({ name: "fxt", displayName: hello.source, supportedTimeframes: hello.timeframes,
                       capabilities: {} }),
        listSymbols: async () => hello.symbols.map(s => ({ ticker: s.ticker, description: s.description, type: s.type })),
        async getSymbolInfo(ticker) {
            const s = hello.symbols.find(s => s.ticker === ticker);
            return s && { ticker, description: s.description, type: s.type, timezone: "America/New_York",
                          session: "24x7", mintick: s.tick, pipsize: s.pip,
                          timeframes: { finest: hello.timeframes[0], default: hello.start.charts[0].timeframe, list: hello.timeframes } };
        },
        async getBars(ticker, tf, range = {}) {
            const rows = await host.request("bars", { symbol: ticker, tf, start: range.from ?? null,
                                                      end: range.to ?? null, limit: range.limit ?? null });
            const key = keyOf(ticker, tf);
            if (rows.length) newest.set(key, Math.max(newest.get(key) || 0, rows[rows.length - 1][0]));
            return rows.map(toBar);
        },
        subscribe(ticker, tf, onBar) {
            const key = keyOf(ticker, tf);
            if (!listeners.has(key)) listeners.set(key, new Set());
            listeners.get(key).add(onBar);
            // The clock may have moved between loading the history and this call: catch up.
            watchChanged().then(() => host.request("bars", { symbol: ticker, tf, start: newest.get(key) ?? null, limit: 5000 }))
                .then(rows => { if (listeners.get(key)?.has(onBar)) rows.forEach(r => onBar(toBar(r))); });
            return () => {
                const set = listeners.get(key);
                if (!set || !set.delete(onBar)) return;
                if (!set.size) { listeners.delete(key); watchChanged(); }
            };
        },
    };

    // ---- look: follow the shell's theme
    const chartTheme = t => ({
        background: t.chart.background, textColor: t.chart.text, gridColor: t.chart.grid, borderColor: t.colors.border,
        upColor: t.chart.upCandle, downColor: t.chart.downCandle, fontFamily: `"${t.font}", sans-serif`,
        ui: { accent: t.colors.accent },
    });
    function applyPageTheme(t) {
        document.body.style.background = t.colors.bg;
        document.documentElement.style.scrollbarColor = `${t.colors.textFaint} transparent`;    // the library's dialogs inherit it
    }

    // ---- the workspace
    let ws = null;
    let saved = hello.layout;
    const storage = {
        get: () => saved,
        set: (_key, value) => { saved = value; host.call("saveLayout", value); },
    };

    function reportActive() {
        const cell = ws && ws.active;
        if (cell) host.call("activeChart", cell.symbol.split(":").pop(), TF[cell.timeframe] || cell.timeframe);
    }
    function follow(cell) {
        marks.attach(cell.chart);
        cell.chart.on("market:changed", () => setTimeout(reportActive, 0));
    }

    function open() {
        const first = !saved, { rows, cols, charts } = hello.start;
        const names = charts.map((_, i) => "c" + (i + 1));
        newest.clear();
        ws = new VelaWorkspace(el, {
            layout: layoutForGrid(rows, cols).id,
            symbol: charts[0].symbol,
            timeframe: charts[0].timeframe,
            bars: 3000,
            cells: Object.fromEntries(charts.map((c, i) => [names[i], { symbol: c.symbol, timeframe: c.timeframe }])),
            providers: { fxt: () => provider },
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
