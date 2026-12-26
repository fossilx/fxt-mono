// The chart workspace: tiling, menus, drawings and saved layouts come from Vela; bars, indicators
// and the clock come from Python.
(async () => {
    "use strict";
    const { VelaWorkspace, sharedBarStore } = window.VelaKit;
    const el = document.getElementById("workspace");
    const host = await window.connectHost();
    const hello = await host.request("hello");
    window.registerPythonIndicators(host, hello.indicators);

    const TF = { D: "1D", W: "1W" };                             // the library's short spellings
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
                          timeframes: { finest: "1", default: "60", list: hello.timeframes } };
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
    let saved = await host.request("load_state");
    const storage = {
        get: () => saved,
        set: (_key, value) => { saved = value; host.request("save_state", { state: value }); },
    };

    function open() {
        const first = !saved;
        newest.clear();
        ws = new VelaWorkspace(el, {
            layout: "4",
            symbol: "EURUSD",
            timeframe: "60",
            bars: 3000,
            cells: {
                main: { symbol: "EURUSD", timeframe: "60" },
                entry: { symbol: "EURUSD", timeframe: "15" },
                trend: { symbol: "GBPUSD", timeframe: "240" },
                daily: { symbol: "USDJPY", timeframe: "1D" },
            },
            providers: { fxt: () => provider },
            timeframes: hello.timeframes,
            theme: chartTheme(host.theme),
            sync: { crosshair: true },
            live: true,
            volume: false,
            bottombar: false,                                    // its clock shows the real time, not the replay's
            autofocus: true,
            countdown: false,
            settings: { hidden: ["canvas.theme", "scales.price-scale.countdown"] },
            persist: "fxt-charts",
            storage,
        });
        if (first) {
            const chart = ws.cell("main").chart;
            chart.addNativeIndicator("fxt.bbands", { inputs: { length: 20, mult: 2 } });
            chart.addNativeIndicator("fxt.bbands", { inputs: { length: 50, mult: 2.5, color: "#f0b429" } });
            chart.addNativeIndicator("fxt.rsi");
            ws.cell("entry").chart.addNativeIndicator("fxt.ema", { inputs: { length: 50 } });
            ws.cell("trend").chart.addNativeIndicator("fxt.macd");
            ws.cell("daily").chart.addNativeIndicator("fxt.donchian");
        }
        const key = (id, keys, label, name) => ws.keymap.register({
            id, keys, label, category: "Replay", run: () => { host.call(name); return true; } });
        key("fxt.forward", "shift+arrowright", "Forward one step", "stepForward");
        key("fxt.back", "shift+arrowleft", "Back one step", "stepBack");
        key("fxt.play", "shift+arrowdown", "Play or pause", "togglePlay");
        window.fxtWorkspace = ws;                                // for the console and the tests
    }

    // Going back in time: drop every loaded bar and build the same workspace again.
    function reopen() {
        saved = JSON.stringify(ws.getState());
        ws.destroy();
        listeners.clear();
        sharedBarStore.clear();
        el.replaceChildren();
        open();
    }

    const afterPaint = done => requestAnimationFrame(() => setTimeout(done, 0));
    host.on("bars", update => {
        for (const [key, rows] of Object.entries(update.bars)) {
            newest.set(key, rows[rows.length - 1][0]);
            for (const onBar of [...(listeners.get(key) || [])]) rows.forEach(r => onBar(toBar(r)));
        }
        afterPaint(() => host.call("drawn"));
    });
    host.on("rewind", () => { reopen(); afterPaint(() => host.call("drawn")); });
    host.on("theme", theme => {
        host.theme = theme;
        applyPageTheme(theme);
        ws.setTheme(chartTheme(theme));
    });

    // Qt doesn't show a page's mouse cursor inside QML, so report it.
    let shown = "";
    const report = e => {
        const css = e.target instanceof Element ? getComputedStyle(e.composedPath()[0] instanceof Element
            ? e.composedPath()[0] : e.target).cursor : "";
        if (css !== shown) { shown = css; host.call("pageCursor", css); }
    };
    for (const type of ["mousemove", "mousedown", "mouseup"]) window.addEventListener(type, report, { capture: true, passive: true });

    applyPageTheme(host.theme);
    open();
})();
