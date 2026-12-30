// The app's lines and markers (marks.py). They are painted on a layer of our own instead of being
// drawings, so the user can't delete, undo, restyle or save them with the chart, and the app stays
// the only owner of their prices.
window.createMarks = host => {
    "use strict";
    const { registerNativeIndicator, registerRendererLayer } = window.VelaKit;
    const TYPE = "fxt.marks";
    const GRAB = 5;                                              // px around a line that count as on it
    const LABEL = 20;                                            // label height
    const groups = new Map();                                    // name -> {symbol, lines, markers}
    const views = new Map();                                     // id -> View, one per chart
    let nextId = 1, changes = 0;
    let drag = null;                                             // {view, group, line, price, was: price at the start, moved}

    // ---- one per chart: the hook that gives us a layer canvas on it
    class View {
        constructor() { this.id = nextId++; this.spots = []; }
        start(ctx) {
            this.ctx = ctx;
            views.set(this.id, this);
            ctx.emit({ series: [] });
            this.repaint();
        }
        setInputs() {}
        onBars() {}
        onViewport() {}
        suspend() {}
        resume() { this.repaint(); }
        stop() { views.delete(this.id); this.ctx = null; if (drag && drag.view === this) drag = null; }
        get symbol() { return host.idOf(this.ctx.symbol); }
        repaint() { if (this.ctx) this.ctx.pushData({ view: this.id, change: ++changes }); }
    }
    registerNativeIndicator({
        type: TYPE, title: "Lines", shortTitle: "Lines", paneHint: "price", overlay: true,
        legend: false, catalog: false, multiInstance: false,
        inputsSchema: () => [], defaultInputs: () => ({}), create: () => new View(),
    });

    const color = c => c.startsWith("@") ? host.theme.colors[c.slice(1)] || "#888888" : c;
    const repaint = symbol => { for (const v of views.values()) if (!symbol || v.symbol === symbol) v.repaint(); };
    const priceOf = (group, line) =>
        drag && drag.group === group && drag.line.id === line.id ? drag.price : line.price;

    // the bar that holds a time
    function barIndex(bars, time) {
        let lo = 0, hi = bars.length - 1, at = -1;
        while (lo <= hi) {
            const mid = (lo + hi) >> 1;
            if (bars[mid].time <= time) { at = mid; lo = mid + 1; } else hi = mid - 1;
        }
        return at;
    }

    function paint(canvas, view, args) {
        const { coords, scale, bounds, bars, theme } = args;
        // The canvas also covers the price and time axes; `coords` only describes the plot.
        const w = coords.width, dpr = coords.dpr || 1;
        const pw = Math.round(canvas.clientWidth * dpr), ph = Math.round(canvas.clientHeight * dpr);
        if (canvas.width !== pw || canvas.height !== ph) {
            canvas.width = pw;
            canvas.height = ph;
        }
        const g = canvas.getContext("2d");
        g.setTransform(dpr, 0, 0, dpr, 0, 0);
        g.clearRect(0, 0, canvas.clientWidth, canvas.clientHeight);
        if (!view) return;
        view.args = args;
        view.canvas = canvas;
        view.spots = [];
        const digits = view.digits = host.digits(view.symbol);
        const top = bounds.top, bottom = bounds.top + bounds.height;
        const font = theme.fontFamily || "sans-serif";
        g.save();
        g.beginPath();
        g.rect(0, top, w, bounds.height);
        g.clip();

        g.font = `500 11px ${font}`;
        g.textBaseline = "middle";
        for (const [name, group] of groups) {
            if (group.symbol !== view.symbol) continue;
            for (const m of group.markers) marker(g, m, args);   // under the lines and their labels
            for (const line of group.lines) {
                const price = priceOf(name, line);
                const at = coords.priceToY(price, scale, bounds);
                if (!Number.isFinite(at)) continue;
                // Off the visible prices: keep the label at that edge, with an arrow and no line.
                const off = at < top ? "↑" : at > bottom ? "↓" : "";
                const y = Math.max(top + LABEL / 2 + 2, Math.min(bottom - LABEL / 2 - 2, at));
                const i = line.start === null ? -1 : barIndex(bars, line.start);
                const x = i < 0 ? 0 : Math.max(0, coords.logicalToX(i));
                const last = line.end === null ? bars.length : barIndex(bars, line.end);
                const x2 = line.end === null ? w : Math.min(w, coords.logicalToX(last));
                if (x >= w || x2 < 0 || last < 0) continue;
                if (off && (!line.label || line.end !== null)) continue;
                view.spots.push({ name, line, price, off, y: off ? y : at, x, x2: Math.max(x + 1, x2), labelY: y });
            }
        }
        // Labels sit at the right; push them apart where lines are close.
        view.spots.sort((a, b) => a.y - b.y);
        const spots = view.spots.filter(s => s.line.label);
        for (let n = 1; n < spots.length; n++)
            spots[n].labelY = Math.max(spots[n].labelY, spots[n - 1].labelY + LABEL + 2);
        const over = spots.length ? spots[spots.length - 1].labelY + LABEL / 2 + 1 - bottom : 0;
        if (over > 0) {
            let limit = bottom - LABEL / 2 - 1;
            for (let n = spots.length - 1; n >= 0; n--) {
                spots[n].labelY = Math.min(spots[n].labelY, limit);
                limit = spots[n].labelY - LABEL - 2;
            }
        }

        const hot = drag && drag.view === view ? drag : args.cursor && hit(view, args.cursor.x, args.cursor.y);
        const isActive = s => hot && hot.name === s.name && hot.line.id === s.line.id && s.line.draggable;
        for (const s of view.spots) {                            // all lines first, so none crosses a label
            if (s.off) continue;
            g.strokeStyle = color(s.line.color);
            g.lineWidth = s.line.width + (isActive(s) ? 1 : 0);
            g.setLineDash({ dashed: [6, 4], dotted: [2, 3] }[s.line.style] || []);
            const y = Math.round(s.y) + (g.lineWidth % 2 ? 0.5 : 0);
            g.beginPath();
            g.moveTo(s.x, y);
            g.lineTo(s.x2, y);
            g.stroke();
        }
        g.setLineDash([]);
        for (const s of spots) {
            const c = color(s.line.color), active = isActive(s);
            g.strokeStyle = c;
            const text = [s.off, s.line.text, s.price.toFixed(digits)].filter(Boolean).join("  ");
            const width = g.measureText(text).width + 16 + (s.line.draggable ? 10 : 0);
            const left = Math.max(0, Math.min(w - width - 8, s.x2 === w ? w : s.x2 + 8)), y0 = s.labelY - LABEL / 2;
            s.label = { x: left, y: y0, w: width, h: LABEL };
            g.fillStyle = theme.background;
            g.beginPath();
            g.roundRect(left, y0, width, LABEL, 4);
            g.fill();
            g.lineWidth = 1;
            if (active) { g.fillStyle = c; g.globalAlpha = 0.25; g.fill(); g.globalAlpha = 1; }
            g.stroke();
            g.fillStyle = c;
            let tx = left + 8;
            if (s.line.draggable) {                              // grip
                for (const dx of [0, 4]) for (const dy of [-4, 0, 4]) g.fillRect(tx + dx, s.labelY + dy - 1, 2, 2);
                tx += 10;
            }
            g.fillStyle = theme.textColor;
            g.fillText(text, tx, s.labelY + 0.5);
        }

        g.restore();
    }

    function marker(g, m, { coords, scale, bounds, bars, theme }) {
        const i = barIndex(bars, m.time);
        if (i < 0) return;
        const x = coords.logicalToX(i), y = coords.priceToY(m.price, scale, bounds), c = color(m.color);
        if (x < -20 || x > coords.width + 20) return;
        g.fillStyle = g.strokeStyle = c;
        g.lineWidth = 2;
        g.beginPath();
        if (m.shape === "up" || m.shape === "down") {            // the tip touches the price
            const d = m.shape === "up" ? 1 : -1;
            g.moveTo(x, y);
            g.lineTo(x - 6, y + d * 10);
            g.lineTo(x + 6, y + d * 10);
            g.closePath();
            g.fill();
        } else if (m.shape === "cross") {
            g.moveTo(x - 4, y - 4); g.lineTo(x + 4, y + 4);
            g.moveTo(x + 4, y - 4); g.lineTo(x - 4, y + 4);
            g.stroke();
        } else {
            g.arc(x, y, 4, 0, Math.PI * 2);
            g.fill();
        }
        if (m.text) {
            g.fillStyle = theme.textColor;
            g.textAlign = "center";
            g.fillText(m.text, x, m.shape === "down" ? y - 19 : m.shape === "up" ? y + 19 : y - 12);
            g.textAlign = "left";
        }
    }

    registerRendererLayer({
        id: TYPE, placement: "top", repaintOnCursor: true,
        create() {
            let canvas = null;
            return {
                mount(c) { canvas = c; },
                render(args) { paint(canvas, args.data && views.get(args.data.view), args); },
            };
        },
    });

    // ---- the mouse. These run before the chart's own handlers, so a drag on a line never pans.
    function hit(view, x, y) {
        const a = view.args;
        if (!a || x < 0 || x > a.coords.width || y < a.bounds.top || y > a.bounds.top + a.bounds.height) return null;
        const onLabel = s => s.label && x >= s.label.x && x <= s.label.x + s.label.w && y >= s.label.y && y <= s.label.y + s.label.h;
        let best = null;
        for (const s of view.spots) {
            const far = onLabel(s) ? -1 : x >= s.x && x <= s.x2 && !s.off ? Math.abs(y - s.y) : Infinity;
            if (far <= GRAB && (!best || far < best.far || (far === best.far && s.line.draggable))) best = { ...s, far, view };
        }
        return best;
    }
    function find(e) {
        for (const view of views.values()) {
            if (!view.canvas || !view.canvas.isConnected) continue;
            const r = view.canvas.getBoundingClientRect();
            const x = e.clientX - r.left, y = e.clientY - r.top;
            if (x < 0 || y < 0 || x > r.width || y > r.height) continue;
            // only when the chart itself is under the mouse, not a menu or dialog above it
            const top = e.composedPath()[0];
            if (top instanceof Element && top.closest("button, input, select, a, [role=dialog], [role=menu]")) return null;
            return hit(view, x, y);
        }
        return null;
    }
    const swallow = e => { e.preventDefault(); e.stopImmediatePropagation(); };
    let sending = false;
    function moveTo(e) {
        const { view } = drag, { coords, scale, bounds } = view.args;
        const r = view.canvas.getBoundingClientRect();
        // keep the grabbed point under the mouse, and stay inside the pane
        const y = Math.max(bounds.top, Math.min(bounds.top + bounds.height, e.clientY - r.top - drag.offset));
        const price = Number(coords.yToPrice(y, scale, bounds).toFixed(view.digits));
        if (price === drag.price) return;
        drag.price = price;
        repaint(groups.get(drag.group)?.symbol);
        if (sending) return;
        sending = true;
        requestAnimationFrame(() => { sending = false; if (drag) host.call("dragged", drag.group, drag.line.id, drag.price); });
    }
    function cancel() {
        if (!drag) return;
        const d = drag;
        drag = null;
        repaint();
        if (d.moved) host.call("dragged", d.group, d.line.id, d.was);     // so the app's text goes back too
    }

    let blockClick = false;
    window.addEventListener("pointerdown", e => {
        blockClick = false;
        if (e.button !== 0 || drag) return;
        const s = find(e);
        if (!s) return;
        const r = s.view.canvas.getBoundingClientRect();
        drag = { view: s.view, name: s.name, group: s.name, line: s.line, price: s.line.price, was: s.line.price, moved: false,
                 startY: e.clientY, offset: s.far < 0 ? e.clientY - r.top - s.y : 0 };
        blockClick = true;
        swallow(e);
    }, true);
    window.addEventListener("pointermove", e => {
        if (!drag) return;
        if (!(e.buttons & 1)) return cancel();                   // released outside the window
        if (!drag.moved && Math.abs(e.clientY - drag.startY) >= 3) drag.moved = true;
        if (drag.moved && drag.line.draggable) moveTo(e);
        swallow(e);
    }, true);
    window.addEventListener("pointerup", e => {
        if (!drag) return;
        const d = drag;
        drag = null;
        swallow(e);
        if (!d.moved) host.call("clicked", d.group, d.line.id);
        else if (d.line.draggable) {
            d.line.price = d.price;                              // until the app answers with its own price
            if (d.price !== d.was) host.call("dropped", d.group, d.line.id, d.price);
            else host.call("dragged", d.group, d.line.id, d.was);
        }
        repaint();
    }, true);
    window.addEventListener("pointercancel", cancel, true);
    window.addEventListener("blur", cancel);
    window.addEventListener("keydown", e => { if (drag && e.key === "Escape") { cancel(); swallow(e); } }, true);
    for (const type of ["mousedown", "mousemove", "mouseup", "click", "dblclick"])
        window.addEventListener(type, e => { if (drag || (blockClick && type !== "mousemove")) swallow(e); }, true);

    // ---- for app.js
    return {
        set(update) {
            const before = groups.get(update.group);
            if (update.symbol === null) groups.delete(update.group);
            else groups.set(update.group, update);
            if (drag && drag.group === update.group) {           // its text may change mid-drag, its price can't
                const line = update.symbol !== null && update.lines.find(l => l.id === drag.line.id && l.draggable);
                if (line) drag.line = line; else drag = null;
            }
            if (before) repaint(before.symbol);
            if (update.symbol && (!before || before.symbol !== update.symbol)) repaint(update.symbol);
        },
        // The hook lives in the chart's indicator list, which the user can clear: put it back.
        attach(chart) {
            const add = () => { if (!chart.indicators().some(i => i.nativeType === TYPE)) chart.addNativeIndicator(TYPE); };
            add();
            chart.on("indicator:removed", () => setTimeout(() => { try { add(); } catch (e) { /* chart is gone */ } }, 0));
        },
        cursor(e) {
            if (drag && drag.line.draggable) return "ns-resize";
            const s = find(e);
            return s ? (s.line.draggable ? "ns-resize" : "pointer") : null;
        },
        // for the tests: where each line is on the page
        where: () => [...views.values()].flatMap(v => v.canvas ? v.spots.map(s => {
            const r = v.canvas.getBoundingClientRect();
            return { group: s.name, id: s.line.id, symbol: v.symbol, tf: v.ctx.timeframe, price: s.price, text: s.line.text,
                     off: s.off, x: r.left + (s.off ? s.label.x + 20 : s.x + 40), y: r.top + (s.off ? s.labelY : s.y), left: r.left, right: r.right, top: r.top, bottom: r.bottom };
        }) : []),
    };
};
